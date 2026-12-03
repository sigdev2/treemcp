# Search performance

The [benchmark driver](https://github.com/sigdev2/treemcp/blob/v1.0.0/scripts/benchmark-search.py) in the source checkout creates a versioned
corpus and verifies its pinned SHA-256 digests before starting. The 1,000- and
10,000-file workloads share their generator with `batch.corpus`. The driver
checks the sparse matches against independent path, range and capture values.
It also compares every timed response with a fresh one-worker baseline on the
same filesystem. This checks traversal-order prefixes for structural search and
path-order prefixes for batch search independently.

## Reproduce the measurements

Build the reference and candidate in Release with the same compiler and Qt.
Run the driver from the candidate checkout. Keep each platform on the same
filesystem and hardware for both builds. Pass a JSON file with the source
revisions, build commands, toolchain and storage through `--metadata`.

```sh
python3 -B scripts/benchmark-search.py \
  --binary /path/to/reference/treemcp --binary /path/to/candidate/treemcp \
  --output build/search-performance.json --metadata build/search-environment.json \
  --workers 1 2 4 8 --warmups 2 --repeats 7 --resources --tail-repeats 40
```

On Windows use `python` and the paths to the two `treemcp.exe` files. Include
Qt and the compiler runtime on `PATH` when they live outside the binary
directory. Use `--case` to run a subset and `--tail-case` to collect a separate
p95 series for a specific workload. The default tail series measures the
short inline request sent during a batch and a cancellable scoped search.
If the server publishes the scoped reply before cancellation, the driver
drains replies through a ping, discards that attempt and retries. Each accepted
sample records `cancelRaceRetries`. Three consecutive races stop the run.
The ping is outside the measured interval.

The driver rotates configurations across repeats and excludes the warmup
requests from timing summaries. The OS file cache stays enabled throughout.
Responses are measured over persistent stdio sessions. CLI startup uses a
separate `--version` series. The JSON contains the raw samples, median, range,
wire bytes and files per second for workloads with a known completed file
count. With `--resources`, it also contains the process peak working set on
Windows or peak resident set on Linux and samples open handles or descriptors
about every 10 ms. Memory peaks cover a process's lifetime, including warmup.

## Profile a test build

Configure with `-DTREEMCP_SEARCH_PROFILE=ON` and pass `--profiles` a new directory.
This records JSON lines keyed by process and JSON-RPC ID. Production Release
builds omit the instrumentation. Compare instrumented timings within a separate
series because phase timers add work to each file and match.

The profile includes selected files, logical read calls, parse attempts, query
compiles and executions, queue waits, match collection and serialization. For
scoped structural search, `committed` counts files merged in discovery order.
Read or parse counts above it show speculative work at early termination.
Subtract `listVisitor` from `list` to measure directory enumeration exclusive
of callbacks. Scan time includes coordinator waits, and query time includes
collection. `serialize` sums individual compact JSON encodings during search,
including byte-budget checks and the MCP text content. For a published stdio
reply, add the `ns` of its `wireSerialize` event to include the final envelope
and LF. Match by PID and request ID. Wire bytes are recorded before queueing
the reply. `busy` includes file work on borrowed worker slots. Divide it by
workers times request wall time for the share of worker capacity used by the
request. `collectLock` reports lock acquisition count and total wait time.

In mixed workloads, join sample IDs and process IDs to `cancel` and `finished`
events. Their timestamp difference measures time from server cancellation to
completion of request cleanup. A `released` event covers cancellation before
the request started. In a profiled build, pass `--batch-buffer` once per
`--binary` to compare collection sizes from 1 to 64 on the same executable.
A size of one collects each match directly under the lock.

## Regression thresholds

On a dedicated runner, repeat the same Release configuration to establish the
normal spread before setting thresholds. Use comparisons of two binaries and
select targeted cases and worker counts. The optional `--max-median-ratio`,
`--max-short-p95-ratio` and `--max-memory-ratio` gates compare the candidate with
the reference and return a failing exit status on a breach. Enable the short
p95 gate with a mixed tail series and the memory gate with `--resources`.
Each run writes the raw samples before reporting a failed gate.

### Calibrate per-workload limits

Run the same reference executable in both slots for three or more independent
benchmark invocations. Record the runner, CPU, OS, toolchain, storage and cache
conditions in the `environment` object of the `--metadata` JSON. Keep the driver
checkout, reference executable, machine and options fixed for candidate runs.
From the repository, set `results` to a new output directory containing
`environment.json`, and `reference` and `candidate` to absolute binary paths.
Keep generated reports and limits under an ignored directory such as `build/`.

```bash
scripts="$PWD/scripts"
cd "$results" || exit
measure() {
  python3 -B "$scripts/benchmark-search.py" --binary "$reference" --binary "$1" \
    --output "$2" --metadata environment.json --resources --workers 1 2 4 8 \
    --case 1000.sequential --case 1000.concurrent --case 1000.batch-many \
    --case large.single --tail-case mixed --warmups 2 --repeats 7 --tail-repeats 40
}
for run in 1 2 3; do measure "$reference" "aa$run.json" || exit; done
python3 "$scripts/search-thresholds.py" calibrate aa{1,2,3}.json --output limits.json || exit
measure "$reference" holdout.json && python3 "$scripts/search-thresholds.py" check limits.json holdout.json
measure "$candidate" candidate.json && python3 "$scripts/search-thresholds.py" check limits.json candidate.json
```

For each workload and worker count, the [calibration tool](https://github.com/sigdev2/treemcp/blob/v1.0.0/scripts/search-thresholds.py) computes elapsed
median and process peak memory from the raw samples. For tail series it also
computes nearest-rank p95 of the short request in `mixed.tail`, or of elapsed
time for other workloads. For each metric, divide the larger of the two
same-binary measurements by the smaller in each run. The limit is the largest
observed ratio plus 10% relative headroom, rounded up to the next hundredth.
The 10% is a chosen allowance. The report retains each observed ratio.

Freeze the limits before checking a fresh same-binary run and a deliberately
slowed build. A check compares candidate/reference for every metric. Exit 0
means all ratios passed, 1 identifies the breaches and 2 identifies an invalid
comparison. A changed reference executable, recorded environment, corpus,
workload or sampling configuration requires a new calibration. A breached
same-binary holdout is evidence of noise to investigate before adopting that
limit for releases. Dedicated-runner calibration and enforcement are planned
[after 1.0.0](../../ROADMAP.md#after-the-100-release).

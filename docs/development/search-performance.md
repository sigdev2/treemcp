# Search performance

Run `scripts/benchmark-search.py` from the source checkout. It verifies the corpus hashes before timing. The 1,000- and
10,000-file workloads share their generator with `batch.corpus`. The driver
checks the sparse matches against independent path, range and capture values.
It also compares every timed response with a fresh one-worker baseline on the
same filesystem. This checks traversal-order prefixes for structural search and
path-order prefixes for batch search independently.

## Compare 10, 100, 1,000 and 10,000 files

Use the separate `--scale` suite with two Release executables on the same host.

```sh
python3 -B scripts/benchmark-search.py --scale \
  --binary /path/to/reference/treemcp --binary /path/to/candidate/treemcp \
  --output build/scale.json --workers 1 8 --warmups 2 --repeats 7 --resources
```

Each Python file defines one distinct two-line function. Directories contain
up to 100 files. This measures the cost of opening, reading, parsing and
searching many small files. Use the large and dense cases below to assess
other file sizes and match densities.

The scale suite prints median source throughput in **kbit/s** for each
binary and worker count. Each case records `sourceBytes`, the sum of the
generated file sizes. Each sample reports `sourceKbitPerSecond` as
`sourceBytes × 8,000,000 / elapsedNs` (1 kbit = 1,000 bits). The interval
includes sending the requests, scanning and receiving the replies over
stdio. Count each input file once even when multiple queries share it.
Response size is recorded separately as `wireBytes`. For each configuration
the JSON summarizes the measured rates after warmup. Compare the medians
with `100 × (candidate / reference − 1)` for percentage change.

| Case suffix | Work completed per sample |
| --- | --- |
| `single` | One `structural_search` with an exact identifier predicate. |
| `batch-many` | One `batch_search` with two predicates over the same files. |
| `definitions` | One `symbol_search` for a function name, or five sequential calls covering disjoint groups of 2,000 files at 10,000. |

The last case respects the 2,048-file limit per symbol request. Its elapsed
time includes all calls and its throughput counts each file once. The driver
checks every scanned path for definitions, all batch counters and the exact
matches and ranges. It compares every timed reply with the reference running
on one worker. The report records the temporary project root as
`$WORKSPACE_ROOT` for repeatable comparisons. Each case lists the binary
index, worker count, raw samples and median in nanoseconds. The scale suite
has its own corpus manifest and leaves the release calibration cases unchanged.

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
Windows or peak resident set on Linux, resident bytes before and after each
exchange, and handle or descriptor samples about every 10 ms. Memory peaks
cover a process's lifetime, including warmup. `--case long.free` sends a ping
after draining the batch reply. Run `--case long.paused --profiles <directory>`
with profiled binaries to send the ping after the writer takes the large batch
reply. The client waits for the server to handle the ping before it resumes
reading. It verifies that the batch is still outstanding during ping handling
and that the complete batch line precedes the ping line.

## Profile a test build

Configure with `-DTREEMCP_SEARCH_PROFILE=ON` and pass `--profiles` a new directory.
The benchmark sets `TREEMCP_SEARCH_PROFILE_DIR` for the server. With a nonempty
value, the instrumented server records JSON lines keyed by process and JSON-RPC
ID and omits the [read-only hints](protocol.md#read-only-tools). Production
builds omit the instrumentation. Compare instrumented timings within a separate
series because phase timers add work to each file and match.

| Profile fields | Interpretation |
| --- | --- |
| Reads, parse attempts, query compiles/executions, `committed` | Reads or parses above files committed in discovery order measure speculation. |
| `list`, `listVisitor`, query time | Subtract visitor time from listing time for enumeration alone. Scan time includes waits and query time includes match collection. |
| `serialize`, `wireSerialize` | Sum the time spent encoding result content and calculating search budgets with the time spent encoding the final line. The intervals are disjoint. Match by PID and request ID. Wire bytes include LF. |
| `compileNative`, `compilePostprocess` | Compare time in Tree-sitter with time spent processing compiled patterns and predicates. |
| `batchCopy`, `batchInsert`, `batchEvict` | Count copied matches, retained-set insertions and evictions. |
| `directoryEntries`, `exactLookupEntries`, `exactLookupFallbacks` | Count main traversal entries, entries examined in POSIX helper listings, and the number of those listings. |
| `invalidNames` | Count non-hidden entries skipped during traversal because their component names fail portable workspace validation. |
| `readyBytes`, `outputQueuedBytes` | Track completed wire buffers awaiting publication and bytes owned by the writer, including the record being written. |
| `replyReady`, `outputWriteStarted` | Identify when the worker has a prepared reply and when the writer takes ownership of a line. |
| `pingInput`, `pingReceived`, `wireSerialize` | Match by request ID. `pingInput` records when the native read returns the chunk that completes the frame. `pingReceived` records entry into frame handling. Client send and receive times measure the full exchange. `preparedInWorker` identifies replies serialized before publication. |
| `busy`, `collectLock` | Divide busy time by workers × wall time for worker utilization, including borrowed slots. Lock counts and wait time show collection contention. |
| `cancel`, `finished`, `released` | Match by process and request ID for cancellation-to-cleanup latency. `released` marks the return of request admission after cleanup. |

Use one `--batch-buffer` per `--binary` to compare group sizes 1–64 in a
profiled build. A value of one merges each match under the lock.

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
`environment.json`, and `reference` and `control` to absolute binary paths.
Use a separate control build that inserts a 30 ms delay before parsing
each source of at least 100,000 bytes. Keep generated reports and limits
under an ignored directory such as `.local/docs/`.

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
measure "$reference" holdout.json || exit
python3 "$scripts/search-thresholds.py" check limits.json holdout.json || exit
measure "$control" control.json || exit
python3 "$scripts/search-thresholds.py" check limits.json control.json
```

For each workload and worker count, the calibration tool computes elapsed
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
limit for releases. Keep the control report and confirm that the expected
workload timings breached the limits. An invalid report fails qualification.

### Check a release candidate

Run this local check twice before creating a release tag, once on Windows
with NTFS and once on Linux under WSL2 with ext4. Reserve the host for one
run at a time. Use the [frozen limits](#calibrate-per-workload-limits)
for that platform. Keep the reference executable, its frozen `limits.json`,
calibration reports and reproduction commands outside disposable build trees
in local storage. Never fit limits to the candidate.

Build the reviewed commit in Release with the recorded toolchain. Verify
the host, power plan, filesystem, temporary directory, cache conditions
and driver against the calibration record. Create a metadata JSON with
the verified `environment` object, the full lowercase Git commit ID as
`candidateRevision`, and the configure and build commands. The operator
verifies the build provenance and host settings. The script compares the
recorded environment, reference digest and measured configuration with the
policy. Use absolute paths and a new output directory for each comparison.

```sh
python3 -B scripts/search-thresholds.py release "$limits" \
  --reference "$reference" --candidate "$candidate" \
  --metadata "$metadata" --output "$output"
```

On Windows use `python` and the same arguments on one line. Set `TEMP`
and `TMP` to the calibrated directory and put the runtime libraries on
`PATH`. The command first exercises both Windows executables in separate
processes and retains `warmup.json`. Warmups inside the measured processes
alone cannot reset a lifetime memory peak.

Require exit 0 and all calibrated limits on **both** platforms for the same commit.
Keep `candidate.json` with the binary hashes and samples alongside
`verdict.json`, which records the revision, policy and report digests, and
any violations. Exit 1 means a limit was exceeded. Preserve the failed
report and check for measurement noise with a same-binary run before
attributing a slowdown to the candidate. Exit 2 indicates a failed
measurement or invalid inputs. Resolve either failure before tagging.
To review a completed report, run
`python3 -B scripts/search-thresholds.py check "$limits" "$output/candidate.json"`.

## Calibrate admission and memory budgets

Keep the existing same-binary calibration and regression gates. Extend the
workload matrix before changing scheduler weights or enabling a higher input
limit. Profiling is test-build instrumentation only. Use uninstrumented Release
binaries to qualify production latency and memory.

- At 1, 2, 4 and 8 workers, exercise query-only, single-file, scoped, batch and
  graph workloads as they become available. Include mixed short/long requests,
  competing coordinators, saturated queues, cancellation and a slow reader.
- Vary scope size, file size, syntax-tree density, match density, query count,
  retained result size and graph fan-out. For the large-file opt-in,
  compare 8, 16 and 32 MiB cases, including inputs near and above the active cap.
- Record request/queue latency, short-request p95, throughput, read/parse counts,
  peak and steady-state RSS or working set, retained bytes where measurable,
  outstanding descriptors/handles, rejection counts and cancellation-to-cleanup
  time. Measure graph intermediate storage separately from reply size.
- Use repeated reference and candidate runs on the same runner, toolchain,
  workload and cache conditions. Verify correctness and deterministic retained
  results across worker counts for equivalent completed scopes. Document any
  deadline- or traversal-dependent differences.
- Select fixed costs and per-class/concurrent memory caps from the measured
  worst relevant workloads with documented headroom. Confirm they protect
  interactive progress and bound work without avoidable rejection of ordinary
  requests. A cost unit is an admission estimate, not a byte reservation.
- Freeze candidate constants and thresholds before independent holdout runs.
  Reject regressions, leaks, starvation or unqualified larger input ceilings.
  Record the accepted values, environment and raw evidence in the release record.
  Do not enable adaptive weights or retain production workload statistics.

For each new tool also benchmark its own representative workloads and compare
model-visible schema, skill and response tokens in the OpenCode scenarios.
Use the same model profile across runs and record the exact model/runtime
revision. Do not substitute token savings for correctness or resource bounds.

### Runtime workloads

Use [qualify-runtime.py](../../scripts/qualify-runtime.py) with the same
compiler and library versions. Use a separate profiled build and fresh
output paths under `.local/docs/`. Create that directory first. On Windows use `python` and make runtime DLLs available.

```sh
python3 -B scripts/qualify-runtime.py "$candidate" .local/docs/trial.json --reference "$reference" --repeats 3
python3 -B scripts/qualify-runtime.py "$candidate" .local/docs/sizes.json --sizes --repeats 1
python3 -B scripts/qualify-runtime.py "$candidate" .local/docs/hold.json --reference "$reference" --holdout
python3 -B scripts/qualify-runtime.py "$candidate" .local/docs/large.json --sizes --holdout --repeats 2
python3 -B scripts/qualify-runtime.py "$profile" .local/docs/phases.json --profile --repeats 1
python3 -B scripts/qualify-runtime.py "$profile" .local/docs/cleanup.json --profile --sizes --workers 1 8 --repeats 1
```

Use 1, 2, 4 and 8 workers with a fresh process per configuration and
one discarded warm-up cycle. The comparison changes from 32 to 48 files
on holdout. It includes one, 16 and 64 queries, single and scoped searches,
a narrow trace, graph fan-out, outlines, a paused reader, competing
coordinators and 18 simultaneous singles against 14 MiB of tool output.
Measure short-call latency four times per cycle. In the size series
require correct outlines at each cap and controlled diagnostic failures
on dense files. Once all dense parse refusals arrive, the size trial checks
resident memory against 128 MiB plus twice the file cap per worker. This
allows for input buffers and catches arenas that retain most parser pages
from the first cycle onward. The profiled size series waits 150 ms before cancellation
to include in-flight parsing. Use the independent boundary and retry
tests in [runtime acceptance](testing.md#runtime-limits-and-isolation).

| Runtime acceptance check | Required bound |
| --- | --- |
| Equivalent scopes | Identical result digests where available |
| Candidate median for a matched case and worker count | At most 1.4 × reference median + 4 ms |
| Short and recovery p95 | Below 200 ms |
| Each interval and process peak | Below 15 s and 2,560 MiB respectively |
| Final versus first recovery | Increase of at most four handles or descriptors and 128 MiB RSS |

Freeze [admission costs](architecture.md#admission-and-resource-accounting),
parser limits and graph charges before the holdout. Check equivalent retained
data, interactive latency, process peaks and recovery. A successful follow-up
can precede cleanup of the cancelled request. Use profile events to distinguish
the two. For feature-specific workloads omit `--reference` and `--sizes`.
Select `--analysis`, `--symbols`,
`--impact`, `--source`, `--inspection` or `--repository`.

## Focused measurements

| Command | Method |
| --- | --- |
| `python -B scripts/measure-graph.py <release-binary>` | Use the generated Python corpus and overlapping selectors. Check incoming edges, discard warm-up and time through JSON decoding. Compare reads and parses separately with `--profile` on a profiling build. Windows needs psutil. |
| `python -B scripts/measure-grammars.py <baseline> <candidate>` | Use stripped installations. Alternate launch order. Measure initialization through ping, then root-only syntax trees in a separate single-worker process per grammar. Compare common grammars separately from additions. |
| `ctest --test-dir <build> -V -R '^workspace.filters$'` | Separate matching time per name from pattern compilation, directory traversal and file reads. |
| [Client measurements](clients.md#token-cost) | Compare model-visible costs separately from server latency. |

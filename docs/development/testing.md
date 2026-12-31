# Testing and release acceptance

Run the [build helper](build.md) with Python available at configure time.
Check `ctest --preset <preset> -N` against the [CI inventory](../../scripts/check-ci-inventory.py).
An omitted suite can leave a successful exit code. Run Debug and Release on
Windows and Linux. To reproduce a failure add `-R '<suite-regex>' -V`.

## Test matrix

| Contract | Required observations | CTest suites |
| --- | --- | --- |
| Transport | Handshake, duplicate IDs, malformed frames, interleaved replies, EOF, memory cleanup | `protocol.decoder`, `protocol.stdio`, ASan `protocol.session-memory` |
| Scheduling | Queue limits, cancellation before publication, failed thread startup, fairness, recovery with a blocked writer | `scheduler.*`, `search.parallel-order` |
| File boundary | Freshness, project isolation, stale IDs, handle swaps, changed-read retry, ignore precedence, binary input, traversal caps | `workspace.*` |
| Custom queries | Predicate validation, repeated captures, cursor and compilation limits, single/batch parity, one read per file and parse per grammar | `search.queries`, `search.query-compile`, `batch.*` |
| Built-in operations | Both transports, dry runs, names, signatures, byte slices, grouped errors, documentation, references, hand-counted metrics | `search.cli`, `search.plan`, `search.skeleton`, `search.symbols`, `search.inspection`, `search.analysis` |
| Graphs | Homonyms, cycles, shortest paths, missing providers, test hints, multiple changes and stable ranking under limits | `search.graph`, `search.repository` |
| Packaging | Bootstrap, self-check, installer trust, skill updates, rejection of profiled packages and modified inputs | `bootstrap.*`, `installer.*`, profile-only `package.reject-profile` |
| Documentation and clients | Check local links, execute commands on fixtures, compare grouped results and verify routing | `docs.examples`, `search.trials`, [client evaluation](clients.md) |

For a new operation add positive and negative fixtures for every advertised
grammar. Check zero-based UTF-8 ranges, edits, deletion, unsupported inputs,
clipping versus incomplete work, cancellation, and resource release.
Update the [language rules](languages.md) and both client examples.

## Reproduce individual checks

`docs.examples` checks TreeMCP versions against CMake, validates release links,
local paths and heading anchors, then runs the user guide and CLI reference
examples on a temporary project. It parses command arguments without executing
shell scripts. Run it separately with `python -B scripts/check_docs.py <binary>`.
`installer.inputs` checks the platform's command in the guide against the
installer digest and runs it with a local download fixture. `installer.local-release`
uses disposable signing keys to exercise updates, backups, repair and downgrade
rejection. After staging, run
`python -B scripts/check-package.py <install-prefix>` to check links in the
installed tree. It checks the list and contents of the packaged user files,
compares all eight descriptors to the installed schemas,
checks `languages` against CLI help and exercises each advertised operation
through MCP, `search` and `call symbol_search`. It also compares previews
with executed plans, a custom pattern and an explained query. The package
checks and OpenCode trials read their example project from the checkout.
The Docker check mounts it read-only, separately from the archive.

`scheduler.stdio-gates` blocks the writer and the sole worker independently.
It observes queue admission, deadline publication and a ping after cancellation
before releasing either thread. It then checks all 96 catalog replies in order,
the deadline response and continued service. `scheduler.stdio` exercises the
production executable with a disconnected reader, stalled EOF and saturation.

| Check | Prerequisites and command |
| --- | --- |
| SDK | In a fresh x86-64 CPython 3.12 environment on Windows or Ubuntu 22.04, run `python -m pip install --require-hashes --only-binary=:all: -r packaging/mcp-ci-requirements.txt`, then `python -m pip check` and `python tests/check_sdk.py <binary>`. |
| UNC project selection | On Windows, set `TREEMCP_UNC_TEST_DIR` to a writable directory on a configured UNC share before running `workspace.stdio`. |
| Ignore behavior | Run `python -B tests/check_ignore.py <binary> --git`. The committed fixtures also run offline in CTest. |
| Process trace | Run `python -B tests/check_process_trace.py <binary> <new-output-dir>`. Linux needs strace and setpriv for root. Windows needs `--nttrace <path-to-NtTrace64.exe>` and the matching NtTrace.cfg beside it. [NtTrace 1.1](https://github.com/rogerorr/NtTrace/releases/tag/v1.1) |

Use an extracted package for traces. Check all tools and grammars, both
interfaces, no writes to sources, no subprocesses or socket activity and no
unexpected executable mappings. Repeat with the parent requesting regular
expression JIT. The server must disable it before initializing Qt.

## Coverage

Use a new Linux Debug build directory, GCC and matching gcov. Run from
the checkout root. Keep previous profile counters out of the build.

```sh
cmake --preset linux-debug -B build/coverage "-DCMAKE_CXX_FLAGS=--coverage -fprofile-update=atomic"
cmake --build build/coverage
ctest --test-dir build/coverage --output-on-failure
python3 -B scripts/test-coverage.py build/coverage --missed
```

The [reporter](../../scripts/test-coverage.py) counts executable lines under
`src/` from `treemcp` and `treemcp_core`, merging line hits by file and line.
It counts non-throw branch outcomes separately. Record compiler, OS, revision
and test selection. Different platforms and flags change the denominator.

## Runtime limits and isolation

| Stress case | Check |
| --- | --- |
| File sizes | `workspace.source-limits` covers below, at and above the cap, both interfaces, subprojects and offsets above the default. `workspace.changed-read` covers retries. |
| Scanner memory | Run `search.scanner-*`. Inspect imports for bypasses. Verify refusal at parser budget, allocator failure behavior in a disposable child and recovery after a refused parse. |
| Admission | `scheduler.stdio-gates` tests exact bounds. Use [runtime workloads](search-performance.md#runtime-workloads) for concurrent dense inputs, paused readers and graph pressure. |
| Retention | Linux ASan `search.request-cleanup` and `protocol.session-memory` check release of per-request data. Use the long-session soak for drift. |
| Windows | `workspace.read-only` verifies deny ACLs. Run `python -B tests/check_job_limits.py <packaged-binary>` to exercise a separate Job Object limit. |

On a disposable Linux host with a trusted extracted package, a C compiler
and the [container prerequisites](security.md#linux-reference-container),
run `sudo python3 -B tests/check_isolated.py /path/to/package` from a
trusted checkout. The Linux package smoke job runs the same check.
Require a real outline, two concurrent dense parse diagnostics and ping,
the configured live cgroup values, no OOM kill, clean EOF and cgroup
removal. A second fresh bundle runs a probe under the same policy.
It checks UID/GID, PID, capability bounding set, no new privileges,
descriptors, procfs, visibility of an outside file and actual write,
socket and fork denials.

## Sanitizers and fuzzing

- **ASan/UBSan:** use the `linux-asan` configure, build and test presets. The vendored parsers are instrumented.
- **TSan:** use `linux-tsan` with Qt Core 6.12.1 built under Clang 15 TSan so Qt synchronization is visible. Supply the instrumented build in `CMAKE_PREFIX_PATH` and the ordinary kit in `QT_HOST_PATH`. Use the CI fork-based Qt process launcher and run `setarch "$(uname -m)" -R ctest --preset linux-tsan` for the LLVM shadow mapping.
- **Fuzzing** uses the `linux-fuzz` preset with Clang 15. Run `python3 -B scripts/fuzz-smoke.py build/linux-fuzz build/fuzz-smoke` locally. CI exercises RPC, workspace and query targets for 15 seconds per change or 900 seconds on the weekly schedule. The runner keeps logs, inputs and failures in its temporary directory. Retain local diagnostics privately during investigation. Add reviewed synthetic regression cases under `tests/fuzz/regressions/<rpc|workspace|query>/` for replay.
  The query corpus uses examples from `search.queries` for all sixteen grammars.
  Each named seed contains the language ID, query and UTF-8 source separated
  by NUL bytes. Without a recognized language ID, the first byte selects
  Python for even values and C++ for odd values.

## Soak

Run the [soak workflow](../../.github/workflows/soak.yml) on `dev` or `main`.
Select an individual profile or `all` for three independent Linux Release jobs.
Each profile uses four workers, seed 7303 and five hours after fixture setup.

| Profile | Purpose |
| --- | --- |
| `classic` | Race two batches, cancel, edit, verify a fresh read and ping each round. |
| `mixed` | Shuffle a fixed set of scenarios across all tools, grammars and scan sizes. Rotate sessions before ID exhaustion. |
| `long-session` | Pace the same scenarios over one process using the remaining ID budget. Exclude pacing waits from operation latency. |

Reproduce a profile in a fresh ignored directory using a binary built from HEAD.

```sh
profile=mixed
revision=$(git rev-parse HEAD)
out=.local/docs/soak-$profile-$revision
mkdir -p "$out"
python3 -B scripts/soak-search.py build/linux-release/treemcp \
  --revision "$revision" --profile "$profile" --seconds 18000 --interval 60 --output "$out/run.jsonl"
python3 -B scripts/soak_report.py "$out/run.jsonl" --profile "$profile" \
  --seconds 18000 --revision "$revision" > "$out/report.md"
```

### Acceptance and evidence

Keep both files from the `soak-<profile>-<commit>-<attempt>` artifact. The
Markdown job summary reports throughput by hour, server CPU (100% per core),
resource peaks, scenario counts and per-operation P50, P95, P99 and maximum
latency. Percentiles use individual observations rounded to microseconds.
The `recovery` measurement includes retries until the graph slot is available.
Compare only like profiles and check sample counts before interpreting tails.

The JSONL records the binary hash, revision, per-interval latency distributions,
PID, progress, memory, open descriptors, thread count, shutdowns and final result.
A round has 45 seconds. Peak RSS across all processes may grow by at most
64 MiB after the first 60 seconds. Between rounds, sampled descriptor and
thread counts must stay within 8 and 4 respectively of the initialized process.
These checks use Linux procfs. They do not measure transient peaks inside a request.

RSS drift is measured separately per PID after five seconds in rotating sessions
and after the full warm-up in `long-session`. The long-session report fits a
linear trend only after at least an hour of post-warm-up observations. Check
sustained growth even when the peak is within budget. The slope alone cannot
establish a leak.

Acceptance requires continuous progress, validated responses, clean shutdowns
and a final `end` with `passed: true` after the requested duration. The reporter
checks the requested profile, revision and duration against the trace. A missing
or inconsistent trace fails the job. A short CI run does not qualify a five-hour run.

## Release gate

Require the full test inventory, [SDK](#reproduce-individual-checks) and [client checks](clients.md),
sanitizers, seeded fuzzing, short soak profiles, [performance thresholds](search-performance.md#check-a-release-candidate)
on both calibrated platforms and the [package audit](dependencies.md#reference-package-audit).
Keep candidate and published-asset evidence separate. Follow [publication](publication.md).

# Release acceptance evidence

The criteria appear in the same order as the [acceptance checklist](acceptance.md).
For each CI run, open the artifact `ci-<preset>`. A suite name in the tables
identifies its testcase in `ci/results.xml`. Its diagnostic output is also
in `<preset>/Testing/Temporary/LastTest.log`. Files under `build/ci/` in the
checkout appear under `ci/` in the artifact. The build job saves the Git revision,
toolchain and preset in `environment.txt` and the enabled suites in `inventory.json`.
“Both” means Windows/MinGW and Linux. Trace and SDK evidence use the two Release
presets. The allocation test runs in `linux-asan`.

## Freshness and persistence

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| All five tools in a read-only workspace and working directory | Both | `workspace.read-only` proves a real create in each directory and an append to the fixture are denied, checks all five replies and compares the final contents. Windows uses a deny ACL and Linux uses mode bits. |
| Process-owned filesystem writes and protocol-only stdout | Both | `check_process_trace.py` saves raw native calls in `build/ci/trace/` and the verdict in `trace.log`. Every protocol write must account for a received frame. `protocol.stdio` and `bootstrap.cli` check framing and diagnostics. |
| Edits and deletion without restarting | Both | `workspace.stdio` and `batch.correctness` compare captures before and after edits and require the deleted file to disappear in the same session. |
| Request data released | Linux ASan | `search.request-cleanup` records allocator events across the caller and worker during directory searches, including source, parse, query and result allocations. Each measured request uses changed input. Every observed allocation must be freed after the caller releases its reply. `protocol.session-memory` checks the live session's ID history separately. |
| Persistence dependencies, child processes and network access in singles and batches | Both | The production targets link Qt Core, yyjson and the embedded Tree-sitter runtime and grammars. Workspace opens request read access. The catalog reads compiled-in resources. Compare the [dependency inventory](dependencies.md) with `runtime-libraries.txt` and the Release trace of the running server. |
| Fresh work on repeated requests and OS cache effects | Both, Linux native counters | `workspace.read-only` and the process traces require repeated reads. `batch.shared-work` counts parses on the next call. The [benchmark driver](search-performance.md#reproduce-the-measurements) records the OS cache conditions and warmups. |

## Protocol and transports

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| Pinned revision and handshake | Both | `protocol.stdio` and the 1.26.0 SDK run in `sdk.log`. |
| 1,000 interleaved request IDs | Both | `protocol.stdio` correlates the responses with their original requests. |
| Framing, schemas and transport parity | Both | `protocol.decoder`, `protocol.stdio`, `search.stdio` and `sdk.log` exercise decoding, discovery and validation. `search.cli` compares all five tools with MCP, including stdin JSON. |
| Recovery after malformed JSON, invalid arguments and unknown methods | Both | `protocol.decoder` and `protocol.stdio` assert error replies and subsequent successful requests. |
| Cancellation of queued, running and completed-but-unpublished work | Both | `scheduler.stdio`, `batch.correctness` and `scheduler.publication`. The latter delivers cancellation when the real single or batch completion event reaches the session, then verifies the following call publishes normally. |
| EOF under concurrent load | Both | `scheduler.stdio` closes input with single, queued and batch work pending and checks bounded exit and remaining stdout. |

## Filesystem safety

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| Absolute, parent, NUL, device and alternate paths | Both | `workspace.stdio` tests the same selector corpus through single-file and scope inputs. |
| Links and replacement during traversal | Both | `workspace.stdio` swaps a directory with a junction on Windows or a symlink on Linux during explicit and recursive searches. `workspace.entry-replacement` changes a listed regular file into a directory inside the enumeration callback. |
| Validate the opened handle | Both | `workspace.entry-replacement` checks the reopened entry's type. `workspace.stdio` covers Windows hidden/reparse files and write-sharing conflicts, and Linux sockets, FIFOs and a renamed root. Linux `workspace.traversal-limits` injects an inode mismatch at the final handle check. |
| One changed-read retry, then a diagnostic | Both | `workspace.changed-read`. Linux appends during the first native read and also injects EINTR and EIO. Windows denies a data writer and uses a separate attributes handle to change the real timestamp during reading. Both count attempts for zero, one and two changes. |
| Ignore/include/exclude, hidden, binary, root and overlapping paths | Both | `workspace.ignore-pattern`, `workspace.ignore`, `workspace.stdio`, `batch.correctness` and the Git reference run in `ignore.log`. Linux `workspace.traversal-limits` checks the listing boundary and fallback type lookup. |

## Batch search

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| 1. Equivalent matches and IDs | Both | `batch.corpus` compares 16 queries on 1,000 files and two on 10,000 against independent singles and known captures. |
| 2. Shared reads and parses | Linux, both | Linux `batch.shared-work` counts native reads and Tree-sitter parses for 16 items. Both run `batch.correctness` against expected statistics. |
| 3. Overlapping scopes | Both, Linux counters | `batch.correctness` checks matches and statistics. `batch.shared-work` counts actual operations on repeated selectors. |
| 4. Isolated item errors and request rejection | Both, Linux counters | `batch.correctness` checks malformed structures, aggregate limits and mixed valid/invalid items. `batch.shared-work` verifies zero additional reads/parses for an invalid selector and duplicate IDs. |
| 5. Deterministic global and item limits | Both | `batch.correctness` checks exact top-K matches and item order at 1/2/4/8 workers. |
| 6. Partial output, deadlines and cancellation | Both, Linux cleanup | `batch.correctness`, `scheduler.stdio` and `scheduler.publication` check limits, wire bytes, deadlines and suppressed replies. `batch.shared-work` cancels from a child releasing its tree and requires zero live trees at outer return. |
| 7. Fresh read-only batches | Both, Linux ASan | `batch.correctness`, `workspace.read-only`, `trace.log` and `search.request-cleanup`. |
| 8. Bounded and fair execution | Both | `scheduler.workers` checks queue capacity and ordering. It observes a queued child's state expire on cancellation and a running child's state expire before join returns. `scheduler.stdio` and `batch.correctness` check overload, recovery and interactive progress. Peak memory measurements belong to 7.4. |

## OpenCode integration

The [OpenCode verification record](../integrations/opencode-v2.md#original-mcp-verification-record)
identifies the Windows server binary and client used for the original scenarios.
The [scenario runner](../../tests/check_opencode.py) prints tool outcomes and the
answer. The [1.0.0 qualification record](#treemcp-100) identifies the packaged binary and client outcomes.

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| Exact versions, fixture and mode | Windows | OpenCode verification record, project config and `check_opencode.py` version check. |
| Discover and load the intended skill | Windows | `check_opencode.py:scenario` checks the installed ID and actual skill body returned by the client. The fixture contains a single project skill. See the verification record. |
| Handshake and discovery of five tools | Windows client, both servers | `check_opencode.py:exercise` invokes all five configured tools. `protocol.stdio` and `sdk.log` assert the catalog and handshake directly. |
| Route one query and compatible batches | Windows | `check_opencode.py:exercise` checks single/batch choice, distinct item IDs and read/parse counts. See the verification record. |
| Errors, partial output, shared headers, path rejection and unavailable tools | Windows client, both servers | Client scenarios check partial output, explicit C, rejected paths and unavailable MCP. `search.queries` checks both C/C++ interpretations. The [1.0.0 client scenarios](#opencode-scenarios) cover both CLI fallback outcomes. |
| Namespace and call syntax | Windows | OpenCode standalone direct-tool scenarios assert the actual `treemcp_*` calls. See the verification record. |
| Shipped Qt and Python examples | Both | `search.queries` checks the exact examples against pinned grammars independently of model output. |

## Performance and hardening

| Criterion | Platform | Check and saved result |
| --- | --- | --- |
| Sequential singles, concurrent singles and one batch with a correctness oracle | Both Release | `batch.corpus` pins the sparse matches. The [benchmark driver](search-performance.md#reproduce-the-measurements) checks timed responses in all three modes. |
| Operation counts, bytes, peak memory and latency | Both Release | `batch.shared-work` checks Linux operation counts. The [profiling build](search-performance.md#profile-a-test-build) records per-request phases and counters. The benchmark driver records response bytes, process peak memory, elapsed time and short-request latency under load. |
| Sanitizers and malformed input | Linux | `ci-linux-asan` saves ASan/UBSan CTest results. `ci-linux-fuzz` saves each target's run log, corpus and failure artifacts. `ci-linux-tsan` saves concurrent CTest results and any TSan reports. |
| Concurrent soak smoke | Linux Release | `ci-linux-release` includes `ci/soak.jsonl` with the binary hash, workload counts, latency, RSS, shutdowns and final verdict. |
| Dependency audit, threat review and SBOM | Both packages | The [package audit](dependencies.md#reference-package-audit) maps native files, embedded sources, notices and host dependencies to each archive. See the [threat review](../internals/security.md#release-package-review) and the signed SBOMs in the candidate run. |

## Local verification, 2026-11-27

The five local presets used Qt 6.4.1, MinGW GCC 11.2 on Windows and GCC 11.4
on Ubuntu 22.04 under WSL2. Windows Debug and Release each passed 19/19 tests.
Linux Debug and Release each passed 21/21. Linux ASan/UBSan passed 23/23.
Both Release binaries passed the MCP Python SDK 1.26.0 and Git ignore fixture checks.
Both Release traces recorded one server and five source reads across one tree
inspection, two single searches and two batches. Eight protocol writes matched
the eight replies. Neither tracer observed a filesystem mutation, child process
or network operation. The ASan fixture found zero live measured allocations
after releasing each search reply.

## Local hardening verification, 2026-11-28

On WSL2 Ubuntu 22.04 with Qt 6.4.1 and Clang 15, all seven concurrent TSan
suites passed three consecutive executions with no reports. The seeded
ASan/UBSan fuzz targets passed 15-second, 120-second and 900-second runs per
target. The 900-second budgets completed 936,260 RPC inputs, 455,579 workspace
inputs and 10,017 query inputs.
The full Linux ASan/UBSan suite passed 25/25. The ordinary Release suites
passed 23/23 on Linux and 20/20 on Windows.

The local 30-second soak used the Linux Release executable built from
`aeefe87b308e01e91bb90684ca37517972865ab9`, SHA-256
`3c6c88abe9355e16e0373c7b0c652c006b85fecf2b7ffa2591de126f631af1af`.
Seed 7303 completed 1,307 rounds with 1,307 verified edits, cancellations and
overload rejections, a 41,447,424-byte peak RSS and process exit code zero.
The [hosted CI run](https://github.com/sigdev2/treemcp/actions/runs/46298290570)
on `9388b7e` passed all eight checks, including 1,110 rounds in the 30-second
Linux Release smoke test. The [24-hour run](../../ROADMAP.md#after-the-100-release)
is planned for after publication.

## Signed package candidate, 2026-11-30

The 0.1.0 reference candidate was built and signed from
`1d3f41476e88038dde8f304b20116b957c826501` on
`refs/heads/release-candidate/7.5`. All 12 required jobs passed.
The release publication job was skipped. The [candidate run](https://github.com/sigdev2/treemcp/actions/runs/46353500848)
uploaded the six files as `signed-packages`. Sign in to GitHub to download
Actions artifacts while they are retained.

| Archive | SHA-256 of the final archive | CTest | SBOM file entries |
| --- | --- | --- | --- |
| `treemcp-0.1.0-win64.zip` | `e8b907901dbbfc39081ec700f0b0d3f76ea2e1ff4cdcc0ad9f9426a68b36141f` | 21/21 | 77 |
| `treemcp-0.1.0-Linux.tar.gz` | `033e1fc384fe0e9ad388115c929f844024fab5a927aee601b5d20f39c53e858c` | 24/24 | 97 |

Windows Server Core LTSC 2022 and Ubuntu 22.04 ran the unpacked program
with only the runtime OS and a read-only mount of the archive contents.
Each verified all nine grammars with self-check, discovered five tools over
stdio, loaded the packaged skill and CLI reference on the test driver, and
captured `refresh` in the shipped Python fixture. Both Release traces recorded
one server, five fixture reads, eight protocol writes, and zero filesystem
mutations, child processes or network activity in the measured workload.

The signing job attested `SHA256SUMS`. A fresh verification job and a separate
download on Windows checked the bundle against the repository, workflow, ref
and exact commit, then verified the four archive and SBOM digests. Both SBOMs
also passed the CycloneDX 1.5 JSON schema and an independent check of every
archived file hash and dependency reference. A changed ZIP failed the checksum
check and a changed manifest failed signature verification. The [threat review](../internals/security.md#release-package-review)
records the dependency assessment for this candidate.

## TreeMCP 1.0.0

The [v1.0.0 release](https://github.com/sigdev2/treemcp/releases/tag/v1.0.0)
uses commit `d26cefc2ef72d75e40310d3357a59a67aebdf069`. The
[candidate workflow](https://github.com/sigdev2/treemcp/actions/runs/46463390217)
passed all 12 required jobs. Its `signed-packages` artifact
includes both archives, CycloneDX inventories, checksum manifest and signature bundle.
GitHub lists 2027-02-28 as the expiry date for that candidate artifact and the
tag run's artifacts. The release page hosts the published archives, SBOMs,
manifest and signature. The raw benchmark report is local.

All five executables below came from the commit above. Each row identifies
the binary exercised. The CI suite counts follow the table.

| Build and platform | Executable SHA-256 | Checks passed | Evidence |
| --- | --- | --- | --- |
| Signed candidate, Windows | `6306bd4acd17717d504f1ff1d7aff9ffe59b375740190e741c4e7932983b5538` | Packaged smoke test and seven OpenCode scenarios, with a separate literal-query check | [Client observations](#opencode-scenarios) |
| Signed candidate, Linux | `61a0b9b7f1391c72fa0c3bb484e2d07985f663c9289e77381b7806d0c193e399` | Packaged smoke test in the clean runtime container | [Candidate workflow](https://github.com/sigdev2/treemcp/actions/runs/46463390217) |
| Local Release, Linux/WSL2 | `6bf98a908df764e0e9cc6028a570d35572119a38db51c5a2c565febf34d8cb5e` | 44 locally calibrated benchmark limits | [Local comparison](#local-benchmark-comparison) |
| Downloaded release, Windows | `62b08d9e69376cb9f49583bf6864a535ca6f6825930652e7759e9241e49b256b` | Self-check, stdio discovery, shipped CLI example and batch-limit boundaries over MCP and CLI | [Published archives](#published-archives) |
| Downloaded release, Linux | `c9ce44f5e4046cb434acb1eccc9fbd0ac3d168315e566ef96a753e46f3271d8c` | Self-check, stdio discovery, shipped CLI example and batch-limit boundaries over MCP and CLI | [Published archives](#published-archives) |

| Candidate check | Result |
| --- | --- |
| Windows Debug and Release | 21/21 suites in each preset |
| Linux Debug and Release | 24/24 suites in each preset |
| Linux ASan/UBSan and TSan | 26/26 and 7/7 suites respectively |
| Seeded fuzz smoke | 84,343 RPC, 143,894 workspace and 223 query executions, 16 seconds each |
| Linux CI soak, seed 7303 | 1,063 verified edit/search, batch, cancellation and overload cycles in 30 seconds, 44,044,288 bytes peak RSS, clean shutdown |
| Both Release transports and packages | MCP SDK 1.26.0 passed. Each OS trace accounted for five fixture reads and eight reply writes with zero filesystem mutations, child processes or network operations. Both clean runtime containers passed the packaged smoke test. |

The [batch-limit contract](../reference/requirements.md#stable-batch-limit-contract)
uses `--max-batch-queries` with a default of 16 and an inclusive range of 1-64.
`batch.correctness` checked both advertised schemas, accepted calls at limits
1, 16, 23 and 64, and rejected one extra item through MCP and the CLI.

The ten embedded source records, native runtime library hashes, imported and
host-provided libraries, and notice mappings matched the signed 7.5 reference.
Only the TreeMCP executable changed among native files on each platform.
The [dependency and threat review](../internals/security.md#release-package-review)
therefore applies to the shipped dependency set. Both candidate SBOMs passed
CycloneDX 1.5 validation and every file digest matched its archive.

### OpenCode scenarios

On Windows, OpenCode 2.1.4 ran in standalone direct-tool mode against the
signed ZIP's executable (SHA-256
`6306bd4acd17717d504f1ff1d7aff9ffe59b375740190e741c4e7932983b5538`).
The runner loaded the ZIP's project config, skill, CLI reference and fixtures
into a temporary Git project. It used MCP `2025-11-25`, Git Bash and local
Gemma 4 26B A4B IT QAT UD-Q4_K_XL via llama.cpp b11748, a 16,384-token
context and a ten-step OpenCode build agent. The
[runner at the release tag](https://github.com/sigdev2/treemcp/blob/v1.0.0/tests/check_opencode.py)
checked that the combined scenario returned an invalid query. The exact input
and diagnostic were verified in the separate call recorded below.

| Scenario | Observed result |
| --- | --- |
| Single search | Found `refresh` in `src/worker.py` at zero-based row 1 |
| Compatible queries | One batch found `dispatch`, `refresh` and `Worker` with two file reads and two tree builds |
| Discovery, shared header and invalid query | Used all five tools across the run, listed nine grammars and inspected the header explicitly as C. The model dropped parentheses in the combined validation prompt. A separate exact-JSON call sent `(missing_node)` and reported `Unknown node type` at UTF-8 byte offset 1. |
| Partial batch | Reported the truncated valid item and the invalid item's error |
| Parent path | Reported the rejected path after one `syntax_tree` call |
| Disabled MCP | Loaded the CLI reference and found `refresh` through the packaged executable |
| Unavailable executable | Loaded the reference, observed the shell launch error and reported the unavailable search |

### Local benchmark comparison

The local Release executable from the same candidate revision passed all 44
[locally calibrated limits](search-performance.md#calibrate-per-workload-limits)
against the 7.4 reference `dbc6893` on WSL2 ext4. The driver verified 544 timed
samples against its corpus oracle at 1, 2, 4 and 8 workers. The raw samples and
binary hashes are retained locally in `build/stage76/final/benchmark.json`.
The dedicated-runner calibration and 24-hour soak are scheduled after 1.0.0.

### Published archives

All 13 jobs in the [tag workflow](https://github.com/sigdev2/treemcp/actions/runs/46521307134) passed.
A separate download of the six [release assets](https://github.com/sigdev2/treemcp/releases/tag/v1.0.0)
verified the workflow signature on `SHA256SUMS` against `refs/tags/v1.0.0`
and the candidate commit. All four manifest entries passed SHA-256 verification.
Both downloaded SBOMs passed CycloneDX validation and matched every archived file.

| Archive | Candidate archive SHA-256 | Published archive SHA-256 |
| --- | --- | --- |
| `treemcp-1.0.0-Linux.tar.gz` | `6cffe7d2387be7d31ae1e78f41bc5820c1e46d13f00146269a0aa590439424a1` | `a6b91d5263fc6c3c38402240b516b47f1e779a309e51563486e90e78acf60dee` |
| `treemcp-1.0.0-win64.zip` | `58bcf9ae218e98ac4fe98af8f7140fdbe2f5312b7d2f81f2c1f54adf7a17ff12` | `78c3a5b78dd2daf523a75d04b78738040ed8e4971db6e859c1565aea8e966fc1` |

The tag workflow rebuilt both archives. Compared with the signed candidate,
only the TreeMCP executable and its runtime inventory changed bytes in each
archive. The packaged skill, fixtures and runtime libraries matched.
The downloaded Windows and Linux executables passed self-check, stdio
discovery, the shipped skill's CLI example, and the configured query-count
boundaries on both transports. See the [verification commands](publication.md#verify-downloaded-packages).
A [later Windows client check](../integrations/opencode-v2.md#windows-verification-2026-12-03)
paired the published executable with the revised integration from the source checkout.

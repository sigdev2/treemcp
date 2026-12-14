# Release verification record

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

The [batch-limit contract](../user/tools.md#batch-search)
uses `--max-batch-queries` with a default of 16 and an inclusive range of 1-64.
`batch.correctness` checked both advertised schemas, accepted calls at limits
1, 16, 23 and 64, and rejected one extra item through MCP and the CLI.

The ten embedded source records, native runtime library hashes, imported and
host-provided libraries, and notice mappings matched the signed 7.5 reference.
Only the TreeMCP executable changed among native files on each platform.
The [dependency and threat review](security.md#release-package-review)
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
boundaries on both transports. See the [verification commands](../user/install.md#verify-downloaded-packages).
A [later Windows client check](#windows-verification-2026-12-03)
paired the published executable with the revised integration from the source checkout.

## Post-release verification, 2026-12-14

### Five-hour search soak

The [manual workflow](https://github.com/sigdev2/treemcp/actions/runs/49223399040)
verified `main` at `d78763057a7cd595c84857999791a4b95a9d50c9`. The Linux
Release executable had SHA-256
`c02bcb7874d4ce1acd26d3839a9947e669e047468ed88000d3a8dbd24b4d965d`.
With four workers and seed 7303, the workload completed 671,245 rounds
in 18,000.017 seconds. Each round exercised batch search, overload,
cancellation and a fresh search after an edit. All 410 samples showed
progress. The longest round took 423 ms against a 45-second deadline.

Peak RSS rose from 42.26 MiB after the first minute to 45.36 MiB, a
3.11 MiB increase against the 64 MiB allowance. All 205 sessions exited
with code 0. The final event recorded `passed: true`. The retained local
`soak.jsonl` includes the latency and RSS series. The
[artifact](https://github.com/sigdev2/treemcp/actions/runs/49223399040/artifacts/16743090803)
archive matched GitHub's SHA-256
`3e06c76ff3a7da9d70c210e82c3c88916e5845b8ab448125eaf0aef4f54a76d0`.

### Local performance calibration

The following commit, `48b672731d0d9cb37ee8b5a59d3f25f89ecaeb91`, changed
only documentation. Windows on NTFS and Ubuntu under WSL2 on ext4 ran
separately on the same host. Each platform used three same-binary runs
to set its limits. Both independent checks passed and both controls
detected the injected delay at 1, 2, 4 and 8 workers.

On Windows, a fresh copy of the same executable reproduced a first-run
peak working set increase. A separate warm-up process followed by a full
comparison passed the original limits. The [release check](search-performance.md#check-a-release-candidate)
includes this warm-up. During validation of the command, one additional
Windows same-binary comparison exceeded the short-request p95 limit with
one worker. Two independent repeats passed with the limits unchanged.
The cause remains uncertain. The Linux comparison passed. All reports,
including the outlier, are retained locally with the hardware, toolchains,
cache conditions, commands, reference binaries and frozen limits.

## Windows verification, 2026-12-03

OpenCode 2.1.4 ran the checkout's integration and fixtures with the published
v1.0.0 Windows executable (SHA-256
`62b08d9e69376cb9f49583bf6864a535ca6f6825930652e7759e9241e49b256b`).
The five MCP scenarios passed. The validation call sent `(missing_node)` as C
and received `Unknown node type` at byte offset 1. After tightening the CLI
guide and runner, both fallback scenarios passed with `--workers 2`. Each read
the guide and made one shell call. The missing-executable case reported the
launch diagnostic immediately. The client used Git Bash and local Gemma 4
26B A4B IT QAT UD-Q4_K_XL served by llama.cpp b11748.


## Earlier verification

| Build | Recorded result |
| --- | --- |
| 0.1.0, Windows, 2026-11-26 | OpenCode 2.1.4 passed six MCP scenarios with local Gemma 4 26B A4B QAT Q4 on llama.cpp b11748. The disabled-server scenario preceded CLI fallback support. Executable SHA-256 `4b4844bfac60c62590c163c79e79d176e64ef5c83fa908697f42f66ee864b1f2`. |
| 7.3 hardening | Seven TSan suites passed three local runs. Seeded fuzzing reached 900 seconds per target. Hosted Linux Release completed 1,110 rounds of the 30-second soak. [CI run](https://github.com/sigdev2/treemcp/actions/runs/46298290570) |
| 7.5 signed candidate | Commit `1d3f41476e88038dde8f304b20116b957c826501` passed 12 jobs. Both archive inventories, every file hash and the signing identity were verified. A modified ZIP and a modified manifest failed verification. [Candidate run](https://github.com/sigdev2/treemcp/actions/runs/46353500848) |

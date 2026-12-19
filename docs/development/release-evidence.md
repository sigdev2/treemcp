# Release verification record

## Stage 10 source analysis and query diagnostics

The [stage 10 report](analysis-trials.md) records local checks on 2026-12-18
for metrics and query explanations across all nine grammars. It includes
resource measurements and paired client trials against stage 9. See the
[publication checks](publication.md#qualify-and-publish) for release requirements.

## Stage 9 structural search

The [stage 9 report](symbol-trials.md) records local platform, workload,
isolation and client checks against the 8.6 baseline. It covers the working
tree on 2026-12-18. Release packaging and pre-tag gates remain separate.

## Stage 8.6 runtime limits

Local qualification on 2026-12-18 compared `14068d4` with the working
tree on `stage-8.6-runtime-limits`. Both used Qt 6.4.1 Release on a
Ryzen 9 5900X. Windows 10 Enterprise LTSC used MinGW 11.2 and NTFS.
Ubuntu 22.04 under WSL2 used GCC 11.4 and ext4. The OS cache stayed
enabled. The platform runs overlapped. Apply the separate
[pre-tag checks](search-performance.md#check-a-release-candidate)
on a reserved host before publishing.

The [workload driver](search-performance.md#stage-86-workloads) passed
the 32-file comparison and the 48-file holdout. All checked result digests
matched across builds and worker counts. The large-input series used
the candidate only. Times below are milliseconds. Short p95 uses 20
validations during competing scans. Batch medians use 64 queries.
Peak MiB covers the lifetime of each large-file server, including warm-up,
successful sparse outlines and concurrent dense parse refusals.

| OS | Workers | Short p95 | Batch median | Peak at 8 MiB | 16 MiB | 32 MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 128.44 | 1257.30 | 237.6 | 245.7 | 261.7 |
| Windows | 2 | 3.31 | 680.71 | 461.0 | 475.5 | 512.1 |
| Windows | 4 | 3.06 | 400.04 | 908.8 | 926.7 | 1001.6 |
| Windows | 8 | 3.70 | 271.65 | 1805.7 | 1869.1 | 1975.2 |
| Linux | 1 | 100.70 | 1371.48 | 237.3 | 245.3 | 261.3 |
| Linux | 2 | 2.53 | 610.21 | 463.2 | 479.2 | 511.2 |
| Linux | 4 | 2.50 | 339.91 | 915.1 | 947.1 | 1011.1 |
| Linux | 8 | 3.32 | 245.09 | 1818.8 | 1882.7 | 2010.8 |

With one worker and 8 MiB of repeated `a=b` lines the reference consumed
1848.5 MiB on Windows and 1843.2 MiB on Linux. The candidate stopped
that parse at a 192 MiB cumulative allocation allowance, with peaks near
234 MiB on both systems in the size series. Holdout dense files used one identifier
per line. At 32 MiB with eight workers the highest observed process peak
left 549 MiB below the 2560 MiB test threshold. Linux retained about
2011 MiB resident after that cycle, Windows about 22 MiB. Plan capacity
for allocator retention. All post-warm-up growth checks passed. These
measurements do not bound every grammar or guarantee immediate RSS return.

A separate Linux profile measured 33 reads and parses for the large
graph, with 2,076,772 charged index bytes and an 81,938-byte reply.
The narrow trace charged 65,306 bytes. Batches used 32 reads and parses
for 32 files even with 64 queries. The long reply retained 204,800 capture
text bytes. Maximum cancellation to admission release was 99.203 ms
across the instrumented large-input runs at one and eight workers.
Every overload cycle rejected four excess requests, then answered ping
and validation. No ordinary measured call was rejected.

Debug and Release CTest passed on Windows (29/29) and Linux (32/32).
Both extracted packages passed the CLI and MCP smoke tests. Linux
ASan/UBSan passed 34/34 including request cleanup and session memory.
A 30-second Linux Release soak completed 1,077 rounds of overload,
edit/search, batch and cancellation checks with a clean shutdown.
The Windows ACL fixture verified denied writes and all MCP tools.
The [Linux reference profile](security.md#linux-reference-container)
passed with runc 1.5.3 on WSL2, including two dense parses under the
1 GiB cgroup, stdio shutdown and the separate enforcement probe.
No Windows container isolation claim follows from the ACL fixture.

The local raw archive `benchmarks/2026-12-18-runtime-limits.zip` contains
the environment, executable hashes, samples, profiles and driver.
SHA-256 is `2e8431fa9707ac157eef249465891cf4d08937d5d5522a4a3cf02e822b1d8755`.
After making the `startByte` schema follow the file cap, we repeated both
holdouts and the Linux profiles. The table and profile timings above use
these final binaries. Checked result digests also matched the first holdout.
The additional samples are in `benchmarks/2026-12-18-runtime-offsets.zip`
with SHA-256 `f69efc2967b93e5597b1f239e94b3e3bd9e6f7260456436b5757051d8b207d0f`.
Both archives stay outside version control with the machine-specific benchmarks.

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

## Earlier verification

| Build | Recorded result |
| --- | --- |
| 0.1.0, Windows, 2026-11-26 | OpenCode 2.1.4 passed six MCP scenarios. The disabled-server scenario preceded CLI fallback support. Executable SHA-256 `4b4844bfac60c62590c163c79e79d176e64ef5c83fa908697f42f66ee864b1f2`. |
| 7.3 hardening | Seven TSan suites passed three local runs. Seeded fuzzing reached 900 seconds per target. Hosted Linux Release completed 1,110 rounds of the 30-second soak. [CI run](https://github.com/sigdev2/treemcp/actions/runs/46298290570) |
| 7.5 signed candidate | Commit `1d3f41476e88038dde8f304b20116b957c826501` passed 12 jobs. Both archive inventories, every file hash and the signing identity were verified. A modified ZIP and a modified manifest failed verification. [Candidate run](https://github.com/sigdev2/treemcp/actions/runs/46353500848) |

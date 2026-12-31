# Dependency and release verification

Stage 16, 2026-12-31. These are local results for the 1.1.0 development
tree on Windows x64 and Ubuntu 22.04 x86-64 under WSL2. The examples use
synthetic workspaces and disposable keys. No production key, published
release, GitHub attestation or hosted runner was used in the exercises.

## Repeat builds

The [reference matrix](dependencies.md#reference-package-audit) uses Qt
6.12.1 from the [public Qt 6.12 releases](https://download.qt.io/official_releases/qt/6.12/).
Monitor public patch availability. The [Qt support policy](https://doc.qt.io/qt-6/qt-releases.html)
reserves immediate access to extended LTS releases for commercial customers.

Compared the five SHA-256 values published by Qt with the downloaded
archives from a listed mirror. The [lock](../../packaging/toolchain.json)
also records the extracted runtime and Qt inventory digests. The installer
uses the reviewed checkout, host Python standard library and CMake.
Compromise of that checkout, the host or the upstream publisher is outside
the protection provided by these pins. Modified copies of each input were
rejected before the first extraction.

Used CMake 3.31.10, GCC 15.1.0 on Windows and GCC 11.4 on Linux. Built the
audited Release presets with tests, then repeated packaging from an unpacked
source snapshot with a fresh build tree, restricted environment and tests
disabled. Both platforms also exercised offline kit extraction into new
directories. The [build instructions](build.md#reproduce-a-reference-build)
set `SOURCE_DATE_EPOCH` before compiling resources. Without that variable,
Qt's resource compiler records input modification times.

| Comparison | Windows ZIP | Linux tar.gz |
| --- | --- | --- |
| Archive entries checked against the SBOM | 51 | 75 |
| Native files checked against providers and imports | 5 | 12 |
| Embedded Core records including SLJIT | 18 | 18 |
| Identical archive and CycloneDX bytes on repeat | Yes | Yes, with the same Qt path |

Changing the absolute Linux kit path changed the executable even after
installation replaced the build RPATH. Its digest and the inventory then
changed too. Hold this path fixed when comparing builds. The test measures
repeatability on a given toolchain and OS package set. Hosted CI repeats
the build in a separate directory and compares both files before upload.
The local checks ran without Docker or a fresh hosted VM.

Checked 178 files across 17 pinned upstream commits on both systems.
173 matched their Git blobs. Five differed by the [reviewed patches](../../packaging/vendor-patches.json)
in Tree-sitter's query implementation and public header, and the Kotlin,
Python and Swift scanners. CMake separately checks the complete local
inventory. See the [update procedure](dependencies.md).

## Advisory review

The package audit verifies the actual Qt Core SHA-256, its provider SBOM
and embedded version strings. Both kits report PCRE2 `10.49 2026-09-28`.
The [Qt Base source](https://github.com/qt/qtbase/tree/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/3rdparty/pcre2)
and [PCRE2 10.49](https://github.com/PCRE2Project/pcre2/releases/tag/pcre2-10.49)
agree on the common matcher sources after line-ending normalization. Qt
supplies configuration and generated tables. This identifies the provider's
declared sources and binary revision. It cannot prove every compiler input.
10.49 includes the [September JIT fix](https://github.com/PCRE2Project/pcre2/security/advisories/GHSA-r9hj-j2rw-4q3m).
No backports of the later [10.50 security fixes](https://github.com/PCRE2Project/pcre2/releases/tag/pcre2-10.50)
were identified. Track them when updating Qt.

Reviewed the December [PCRE2 notices](https://github.com/PCRE2Project/pcre2/security/advisories)
and [remaining entries](https://github.com/PCRE2Project/pcre2/security/advisories?page=2)
against the [Qt matcher](https://github.com/qt/qtbase/blob/v6.12.1/src/corelib/text/qregularexpression.cpp)
and [glob compiler](../../src/workspace/WorkspaceFilter.cpp).

| Affected behavior | Reachability in these packages |
| --- | --- |
| JIT code for quantified, recursive, possessive or atomic groups | Both entry points set `QT_ENABLE_REGEXP_JIT=0` before Qt initialization, even if the parent requests JIT. |
| 32-bit compiler or substring-list arithmetic | Both reference builds are x86-64. Qt uses 16-bit code units, with a 64-bit address space. |
| DFA matching at a nonzero offset or substring lists after substitution | The filter path uses ordinary matching. It does not call those APIs. |
| Repeated assertions, large callouts and extended classes | Clients supply globs of at most 512 UTF-16 code units without backslashes. Qt generates the regex. The supported grammar gives no raw regex, callout or assertion quantifier input. |

No matching trigger was identified on these paths. Repeat this assessment
if the accepted grammar, Qt translation or JIT policy changes.

| Other components | Review of the packaged surface |
| --- | --- |
| Qt | The [Qt advisory table](https://www.qt.io/security-advisories) lists fixes for XML issues CVE-2026-16762 and CVE-2026-131915 by 6.12.1. TreeMCP has no XML input. Qt GUI, Network, Remote Objects and Interface Framework are absent from the native dependency graph. |
| zlib and zstd | Windows embeds [zlib 1.4](https://github.com/madler/zlib/releases/tag/v1.4) with [Qt integration patches](https://github.com/qt/qtbase/tree/v6.12.1/src/3rdparty/zlib/patches). Linux imports zlib1g `1:1.2.11.dfsg-2ubuntu9.2` with the [Ubuntu fix for CVE-2022-37434](https://ubuntu.com/security/CVE-2022-37434) and libzstd1 `1.4.8+dfsg-3build1`. [USN-9627-1](https://ubuntu.com/security/notices/USN-9627-1) lists newer Ubuntu releases. Resources come from the executable. No tool accepts a compressed archive or writes gzip streams. |
| ICU | Linux ships [ICU 73.2](https://github.com/unicode-org/icu/tree/release-73-2) from the kit, replacing 56.1. Qt imports conversion, case, collation and time-zone functions. The `genrb` utility in [USN-9210-1](https://ubuntu.com/security/notices/USN-9210-1) is absent. Recheck this older ICU branch with each kit update. |
| GLib | GLib and GThread `2.72.4-0ubuntu2.10` include the [Jammy update](https://ubuntu.com/security/notices/USN-7971-1). GLib imports libpcre3 `2:8.39-13ubuntu0.22.04.1`. Filename matching goes through Qt's PCRE2. |
| Compiler libraries | Windows ships the kit's GCC 15.1.0 SEH and C++ DLLs and MinGW-w64 v12 winpthreads. Linux ships libgcc-s1 and libstdc++6 `12.3.0-1ubuntu1~22.04.5`. TreeMCP uses neither the parallel mode macro nor the GNU parallel search headers in [CVE-2026-114690](https://gcc.gnu.org/pipermail/gcc-patches/2026-October/736734.html). |

These observations apply to the recorded builds. Compare new distro package
revisions and advisories before publishing, even when timings are unchanged.

## Scanner and process limits

The grammar archive import check found no direct C heap imports in any of
the sixteen libraries. The scanner hooks observed state allocation and
destruction for C++, Python, Rust, Ruby, Swift, PHP, Haskell and C#.
JavaScript, TypeScript, TSX and Kotlin have stateless scanners. C, Go,
Java and Zig have none. Python and Swift now use the same hooks as the
other stateful scanners.

The test replaces one Python scanner creation callback in a private
language copy. It requests and frees 200 one-MiB blocks while a second
thread parses normally. Only the over-budget parse fails. A cancellation
during creation discards the tree. All languages parse again after each
case. Separate processes check the abort contract for multiplication
overflow and an injected failed scanner allocation. See [accounting exclusions](architecture.md#admission-and-resource-accounting).

Independently ran two concurrent requests for an 8 MiB dense Python source
with two workers. Both reported the 192 MiB cumulative parser budget error
and the same server answered `ping` on each platform.

- The [Linux OCI profile](security.md#linux-reference-container) enforced
  a 1 GiB cgroup, no swap and the documented process and CPU limits.
  Mount, identity, descriptor, network, fork and EOF checks passed.
- A [Windows Job Object](../../tests/check_job_limits.py) limited job
  commit to 1 GiB and active processes to one before the first request.
  Peak job commit was 452,509,696 bytes in the measured run. This exercise
  does not establish a Windows sandbox or safe bounds for other workloads.

## Installer trust and recovery

Ran both [download examples](../user/install.md) with simulated downloads.
Changing one byte prevented the installer from being promoted to the name
used for execution. Each [release manifest](publication.md) covers two
archives, two inventories and both versioned scripts. The Windows signing
fixture rejected a modified installer even with a matching manifest hash.
It used simulated attestation results and real signatures with temporary
keys. Recovery from a password-protected PFX worked after disposing the
original key, and a wrong password failed.

Both installers upgraded a local 1.2.3 fixture to 1.2.4 with a replacement
key. A signature from the retired key on the correct new manifest failed
before archive download and left the previous installation usable.
Revocation requires distributing the replacement script pin through an
authenticated channel. Previously downloaded installers cannot revoke
their own trust in a compromised key.

## Process traces and filters

Ran NtTrace 1.1 and strace against the extracted packages. Per platform,
one MCP session covered the eight tools, all sixteen grammars, filename
filters, 19 fixture reads and 48 stdout writes. Eighteen separate CLI runs
covered sixteen syntax examples, filtered search and flag-based outline.
The parent requested JIT. The traces showed no child process, network
operation, persistent write or unexpected executable memory. The checks
distinguish file-backed executable code from private allocations and
permission changes. See [the limits of process tracing](security.md#release-package-review)
for network mounts and client handling.

Median nanoseconds per name from [workspace.filters](../../tests/CheckFilters.cpp)
on Release with the Qt interpreter, 11 passes over 1,024 in-memory paths.
Patterns were compiled once. Each positive case matched 512 paths.

| Glob | Windows | Linux |
| --- | ---: | ---: |
| `*.py` | 491 | 262 |
| `src/**/[a-c]*b????.py` | 1,196 | 568 |
| `*a*a*a*a*a*b????.py` | 607 | 492 |
| `*a*a*a*a*ab?.py` (no matches) | 1,054 | 1,140 |

These are local matching costs. They exclude traversal, compilation and
I/O and do not measure the speed difference from enabling JIT.

Release CTest passed 41/41 on Windows and 44/44 on Linux. Linux ASan/UBSan
passed 46/46. TSan passed the selected 11/11 with Clang 15 and instrumented
Qt Core built from the pinned archive. The sanitizer builds are separate
from the traced release packages.

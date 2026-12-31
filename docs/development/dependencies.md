# Dependencies

Runtime components are C++ standard libraries, Qt Core, yyjson and embedded
Tree-sitter runtime/grammar sources. No external MCP SDK, Qt Network, Python, Node.js or shell
process is used by the executable. Development scripts are separate from runtime behavior.

Use the [dependency lock](../../third_party/dependencies.lock.json) for the exact
revisions, licenses and local changes to yyjson, Tree-sitter and the grammars.
The build uses generated parsers from these revisions. TypeScript and TSX share
an upstream revision and scanner header. The reference Qt Core kit is 6.12.1.
[SHA256SUMS](../../third_party/SHA256SUMS) covers the entire vendored subset.
On every configuration CMake
checks the hashes and rejects missing, unlisted or duplicate files.
The runtime's `lib/include` and `lib/src`, and each grammar's generated `src`, are
included directly. Grammar generators are not needed to build the repository.

Ruby, Kotlin, Swift and Zig use ABI 14. PHP, Haskell and C# use ABI 15.
The embedded runtime accepts ABI 13 through 15. Swift uses the generated
release tag and its default parser. The two alternate ABI files are
excluded. PHP uses the mixed markup parser and its shared scanner header.
Haskell includes its generated Unicode table. Zig needs no external scanner.
The Kotlin scanner accepts the closing brace after the last member of a
single-line class. The lock records this local change. The self-check
loads each grammar, parses an example, checks the capture boundaries
and rejects an invalid node type.

The JSON decoder uses [yyjson 0.13.0](https://github.com/ibireme/yyjson/releases/tag/0.13.0).
Keep the CLI and MCP input limits in place independently of parser updates.
The [MCP SDK wheel hashes](../../packaging/mcp-ci-requirements.txt) apply
only to compatibility tests. When updating the SDK, verify the full dependency
set against PyPI for both x86-64 CPython 3.12 platforms before changing the hashes.

Every generated grammar uses `TREE_SITTER_REUSE_ALLOCATOR`. Python and Swift
also have small local changes to route direct scanner state allocations
through the Tree-sitter allocator. See [parser limits](architecture.md#admission-and-resource-accounting).

Local Tree-sitter changes preserve parent constraints when matching wildcard
roots, retain every negated field assertion, recognize the full `MISSING`
keyword and release temporary capture data on unknown fields. The compiler
reports `TSQueryErrorCaptureLimit` at a capture that exceeds the three capture
slots on a query step. It reports `TSQueryErrorNestingLimit` at the first
pattern nested deeper than 128 levels. It records repeated captures while
computing quantifiers and exposes the result through `ts_query_has_repeated_capture`.
After marking captures, the compiler skips the grammar table scan when
neither parent steps nor non-rooted patterns require a subgraph. Queries
with structural constraints still run the corresponding analysis.
The cursor computes progress offsets at callback checkpoints. It skips
field, supertype and sibling lookups only when no pattern can start on the
node and no state is active. Descent and range checks still run.

To update a dependency, check out the intended upstream commit in a temporary
development directory, inspect its license and changes, copy the selected source
directories, re-evaluate the recorded local changes, and regenerate its revision
and hashes for the final checked-in bytes.
Review the diff and run both platform builds and grammar tests. Never replace an
exact revision with a moving branch or silently bypass a checksum failure.

Run `python -B scripts/check-upstream.py build/upstream` with Git and a
private cache. The first run fetches missing commits. The checker verifies
Git objects, the upstream file selection and each local change. Review the
byte-level unified diff for each changed file and update its SHA-256 in
[vendor-patches.json](../../packaging/vendor-patches.json) together with
the lock description. CI rejects missing, extra or altered patches.

The vendored components carry MIT licenses. Qt retains its own upstream licensing
terms. The project's MIT license does not replace them. Release bundles must carry
the applicable Qt/compiler notices and a generated SBOM. The lock file is provenance
metadata, not a complete release SBOM.

## Reference package audit

| Target | Build environment | Runtime baseline |
| --- | --- | --- |
| Windows x64 | Windows Server 2022 CI, Qt 6.12.1 MinGW, GCC 15.1.0 | Windows x64 system DLLs, bundled GCC and winpthreads DLLs |
| Linux x86-64 | Ubuntu 22.04, GCC 11, Qt 6.12.1 gcc_64, Ninja | glibc 2.35 and loader, bundled ICU 73.2 and Ubuntu libraries |

The [installer for the build kit](../../scripts/install-qt.py) uses Python's
standard library and CMake from the build host. Review it with the source
commit. Both workflows check the [downloader and lock hashes](../../packaging/toolchain.sha256)
before execution. Update these after reviewing the corresponding changes.
There is no separate downloader package or pip dependency tree.
The [archive lock](../../packaging/toolchain.json) covers both Qt Base kits,
MinGW, ICU, the TSan source archive, both Qt Base inventories and the native
kit runtimes. For an update compare Qt's published SHA-256 files with the
bytes obtained from another listed mirror. Review inventory changes, source
patches and notices before accepting the new pins. The installer verifies
the complete selected set before extracting any member.

For the audited Release presets, CPack reads the import table of the executable
and every bundled DLL or ELF library. Each library must match the bytes in the
Qt kit, MinGW kit or named Ubuntu package. Unknown providers or host imports
stop packaging. The SBOM sidecar records native imports as dependencies, OS
imports as properties, and each notice as a path to a SHA-256-inventoried file.
The application links the locked Tree-sitter runtime, yyjson and grammar
sources. TypeScript and TSX have separate parsers from one upstream revision.
Their containing executable has its own hash. The SBOM generator reads the
lock and checksums from the release checkout, verifies the notices inside
the archive and records upstream revisions and local changes in the SBOM.

| Provider | Identification and notices |
| --- | --- |
| Qt Core | Reference 6.12.1 kit, Core third-party attributions including PCRE2 10.49 and Windows zlib 1.4, LGPLv3 and GPLv3 texts. [Qt Base source](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/) |
| MinGW runtime | GCC and C++ runtime DLLs, winpthreads and the statically linked MinGW runtime carry the corresponding kit notices and GCC Runtime Library Exception. Qt distributes its own copies of the DLLs. The audit compares both providers. |
| Linux Qt kit | The three ICU 73.2 libraries share the [upstream ICU notice](https://github.com/unicode-org/icu/blob/release-73-2/icu4c/LICENSE). |
| Ubuntu runtime | GLib and GThread, PCRE, zlib, zstd, libgcc and libstdc++ map to the installed Debian package revision and its copyright file. |
| Host | Linux uses the x86-64 ELF interpreter and glibc. Windows supplies the imported system DLLs and API sets. The per-file list is in the SBOM and in the archive's `runtime/libraries.json`. |

The Ubuntu 22.04 release job updates its bundled distro libraries before
building. Both packaging and the independent archive check require
`libstdc++6` at least `12.3.0-1ubuntu1~22.04.5` for
[USN-9793-1](https://ubuntu.com/security/notices/USN-9793-1).
They use Debian version ordering via `dpkg`. The archive check follows
the executable's library dependency in CycloneDX and compares its hashes,
package identifier and version with the bundled runtime inventory.
Review [the minimum version](../../scripts/ubuntu_runtime.py) when changing
the reference distribution or preparing a new release.

The two Qt license texts come from the Qt Base `LICENSES` directory.
The Core notice collects the applicable `qt_attribution.json` entries and
license texts. Regenerate and review these notices when changing the kit.
The CycloneDX graph includes the provider's embedded Core components and
PCRE2's SLJIT attribution. Check the extracted package and its sidecar with
`python -B scripts/check-package.py <root> --archive <archive>`.
## Advisory review

1. Match the archive inventory and SBOM to upstream revisions, distro
   package versions and embedded components. Review provider advisories,
   backports and supported release branches.
2. Trace affected inputs from CLI, MCP, queries, source or globs. Check
   compile flags, runtime options and the [deployment boundary](security.md#release-package-review).
   For Qt Core include the bundled PCRE2 version, 16-bit matching and JIT state.
3. Prefer supported fixes for security or correctness. Recheck patches,
   allocator hooks, notices, runtime imports and both archive smoke tests.
   Keep the dated assessment and raw findings private.

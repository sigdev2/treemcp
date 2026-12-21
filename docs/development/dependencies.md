# Dependencies

Runtime components are C++ standard libraries, Qt Core, yyjson and embedded
Tree-sitter runtime/grammar sources. No external MCP SDK, Qt Network, Python, Node.js or shell
process is used by the executable. Development scripts are separate from runtime behavior.

Use the [dependency lock](../../third_party/dependencies.lock.json) for the exact
revisions, licenses and local changes to yyjson, Tree-sitter and the grammars.
The build uses generated parsers from these revisions. TypeScript and TSX share
an upstream revision and scanner header. The reference Qt Core kit is 6.4.1.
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

The vendored components carry MIT licenses. Qt retains its own upstream licensing
terms; the project's MIT license does not replace them. Release bundles must carry
the applicable Qt/compiler notices and a generated SBOM. The lock file is provenance
metadata, not a complete release SBOM.

## Reference package audit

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
| Qt Core | Reference 6.4.1 kit, Qt Core third-party attributions (including embedded PCRE2), LGPLv3 and GPLv3 texts. [Qt Base source](https://download.qt.io/archive/qt/6.4/6.4.1/submodules/) |
| MinGW runtime | GCC and C++ runtime DLLs, winpthreads and the statically linked MinGW runtime carry the corresponding kit notices and GCC Runtime Library Exception. Qt distributes its own copies of the DLLs. The audit compares both providers. |
| Linux Qt kit | The three ICU 56.1 libraries share the [upstream ICU notice](https://github.com/unicode-org/icu/blob/release-56-1/icu4c/license.html). |
| Ubuntu runtime | GLib and GThread, PCRE, zlib, libgcc and libstdc++ map to the installed Debian package revision and its copyright file. |
| Host | Linux uses the x86-64 ELF interpreter and glibc. Windows supplies the imported system DLLs and API sets. The per-file list is in the SBOM and in the archive's `runtime/libraries.json`. |

The two Qt license texts come from the Qt Base 6.4.1 `LICENSES` directory.
The Qt Core attribution text collects the third-party runtime notices from
the documentation shipped for that version. Regenerate and review these
notices when changing the kit. The packaging audit checks runtime provenance
and the dependency closure. Reassess applicable upstream advisories for each
release candidate.

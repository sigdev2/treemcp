# Dependencies

Runtime components are C++ standard libraries, Qt Core, yyjson and embedded
Tree-sitter runtime/grammar sources. No external MCP SDK, Qt Network, Python, Node.js or shell
process is used by the executable. Development scripts are separate from runtime behavior.

| Component | Pinned source |
| --- | --- |
| Qt Core | Reference installation 6.4.1; minimum required 6.4.1 |
| yyjson (strict UTF-8 JSON reader) | [0.12.0](https://github.com/ibireme/yyjson/releases/tag/0.12.0) |
| Tree-sitter | [v0.25.10](https://github.com/tree-sitter/tree-sitter/releases/tag/v0.25.10) |
| C++ grammar | [v0.23.4](https://github.com/tree-sitter/tree-sitter-cpp/releases/tag/v0.23.4) |
| Python grammar | [v0.25.0](https://github.com/tree-sitter/tree-sitter-python/releases/tag/v0.25.0) |
| C grammar | [v0.24.2](https://github.com/tree-sitter/tree-sitter-c/releases/tag/v0.24.2) |
| Rust grammar | [v0.24.2](https://github.com/tree-sitter/tree-sitter-rust/releases/tag/v0.24.2) |
| JavaScript grammar | [v0.25.0](https://github.com/tree-sitter/tree-sitter-javascript/releases/tag/v0.25.0) |
| TypeScript and TSX grammars | [v0.23.2](https://github.com/tree-sitter/tree-sitter-typescript/releases/tag/v0.23.2) |
| Go grammar | [v0.25.0](https://github.com/tree-sitter/tree-sitter-go/releases/tag/v0.25.0) |
| Java grammar | [v0.23.5](https://github.com/tree-sitter/tree-sitter-java/releases/tag/v0.23.5) |

Exact commits are recorded in [dependencies.lock.json](../../third_party/dependencies.lock.json).
[SHA256SUMS](../../third_party/SHA256SUMS) covers the lock file and every vendored
source, header, grammar metadata file and license. On every configuration CMake
checks the hashes and rejects missing, unlisted or duplicate files.
The runtime's `lib/include` and `lib/src`, and each grammar's generated `src`, are
included directly. Grammar generators are not needed to build the repository.

Local Tree-sitter changes preserve parent constraints when matching wildcard
roots, retain every negated field assertion, recognize the full `MISSING`
keyword and release temporary capture data on unknown fields. The compiler
reports `TSQueryErrorCaptureLimit` at a capture that exceeds the three capture
slots on a query step.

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
Their containing executable has its own hash. The vendored source manifest
and the recorded changes to the Tree-sitter query implementation ship alongside it.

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

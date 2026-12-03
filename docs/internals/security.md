# Security and resource limits

A stdio session owns an immutable workspace directory handle. Tool inputs select
relative names and the standalone root selector `.`. The directory walk streams
entries through open handles and applies scoped ignore and filter rules before
reading source. [Workspace inputs, filters and active limits](../reference/tools.md#workspace-files)

POSIX opens each child with `openat` and `O_NOFOLLOW`, checks its device, inode
and type against a no-follow metadata lookup, and uses nonblocking opens.
Windows opens a single component relative to the parent handle with
`NtCreateFile` and `FILE_OPEN_REPARSE_POINT`. It checks disk type, attributes
and the normalized final handle name. Child handles deny concurrent write and
delete sharing during inspection. On both platforms the reader compares the
opened file's identity, size, modification and change times before and after
the bounded read and retries a detected change at most once.

The production executable must not invoke shells, git, compilers or other tools;
open outbound sockets; or write caches, indexes, logs, temporary files or state.
Diagnostics go to stderr. Build helpers may invoke build tools and write artifacts;
these are development operations, separate from server runtime behavior.

## Enforced limits in 1.0.0

| Scope | Where the limit applies |
| --- | --- |
| Tool input and results | The [tool reference](../reference/tools.md#single-file-limits) defines input sizes, match counts, clipping and the single-response byte limit. [Workspace limits](../reference/tools.md#filters-and-limits) bound candidate files and directory entries separately. |
| Batch request | The [batch contract](../reference/tools.md#batch-search) gives defaults, configurable ranges and aggregate query, match and response budgets. |
| Session | `--workers` selects 1 to 8 shared search workers. The default is the hardware thread count clamped to that range. The [request lifecycle](lifecycle.md) explains admission by request count and cost, overload errors and deadlines. |
| Stdio transport | The [wire limits](../adr/protocol-compatibility.md#wire-limits-and-errors) govern incoming records. The writer can hold 16 MiB of pending output across replies, including the record being written. Exceeding that budget closes the transport. |

Large-file opt-in and sandbox profiles are [open design decisions](../../ROADMAP.md#open-design-decisions).

Threat tests must cover path races, symlink swaps, Windows reparse points, devices,
oversized input, pathological grammar/query execution, overload, starvation,
cancel/complete races, nondeterministic truncation and retention after requests.

## Release package review

The process boundary includes Qt Core and its bundled dependencies. Windows
Qt imports Winsock and network management system DLLs. On Linux, Qt depends
on ICU and GLib. The release traces exercised all five tools and recorded
one process, read-only source access and no network operations. The file
identity, replacement, cancellation, overload and repeated-request checks
cover the workspace and request boundaries exercised by the packaged server.
See the [acceptance evidence](../development/release-evidence.md).

Protocol JSON enters through yyjson. Qt reads tool descriptors from embedded
resources. Tree-sitter processes workspace source and structural queries.
Filename filters use Qt's wildcard-to-regular-expression conversion and
therefore exercise Qt's regex implementation. Qt Core 6.4.1 also contains
XML APIs covered by upstream advisories. The application has no XML input
path. This assessment applies to the current tool catalog and must be
revisited when adding input formats. [Qt XML advisory](https://www.qt.io/blog/cve-2026-16762)

On 2026-11-30 an OSV commit lookup returned no entries for the ten revisions
in the vendored lock. A separate lookup for Qt's embedded PCRE2 10.40 returned
four advisories. The reference executables are x64 and use Qt's 16-bit match
API. They omit the pcre2test tool (CVE-2022-41409) and the 32-bit build path
in CVE-2026-89158. Qt allocates fresh match data and leaves subject copying
disabled (CVE-2026-89161). Qt can use a growable JIT stack (CVE-2026-103111).
TreeMCP accepts globs of up to 512 UTF-16 code units, rejects backslashes,
and converts each path component with Qt's wildcard converter. This grammar
cannot express the recursive captures required by the reported JIT issue.
Structural query predicates compare captures and literals. Reassess this
finding before accepting raw regular expressions or changing that conversion.
[Qt 6.4.1 matcher](https://github.com/qt/qtbase/blob/v6.4.1/src/corelib/text/qregularexpression.cpp)
and [PCRE2 JIT advisory](https://github.com/PCRE2Project/pcre2/security/advisories/GHSA-r9hj-j2rw-4q3m).

The package audit checks native imports and matches shipped libraries and
notices to their providers. The signed manifest binds both archives and both
inventories to the reviewed workflow revision. Verification requires the
expected repository, workflow, ref and commit. A modified archive, substituted
inventory or signature from another ref fails that procedure.
[Dependency audit](../development/dependencies.md#reference-package-audit)
and [verification procedure](../development/publication.md#verify-downloaded-packages).

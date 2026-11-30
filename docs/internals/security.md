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

| Resource | Initial default | Hard cap |
| --- | --- | --- |
| Workers | min(hardware threads, 8) | 64 |
| Queued requests | max(32, 4 x workers) | 4096 |
| Source file | 8 MiB | 256 MiB |
| Files per request | 10,000 | 100,000 |
| Single-search results | 100 | 10,000 |
| Deadline | 30 seconds | 300 seconds |
| Context lines | 0 | 20 |
| Overall response | 16 MiB | 64 MiB |
| Batch query count | 16 | 64 |
| Batch query text | 256 KiB | 1 MiB |
| Batch results | 200 | 10,000 |
| Batch response | 8 MiB | 64 MiB |

The active worker count is capped at eight. The [request lifecycle](lifecycle.md)
describes the enforced request and cost budgets.

This table describes target budgets for the full service. These are design budgets, not measured performance guarantees. Validate input
before enqueue and enforce resource limits during execution and serialization,
including both structured and text representations of the same response.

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

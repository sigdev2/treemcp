# Security and resource limits

A stdio session owns an immutable startup directory handle. `check_workspace`
first compares the absolute project path against the configured startup path by
component. Requests outside the configured scope return a negative match
without opening the requested path. In `multi-project` mode, selection walks
strict descendants from the startup handle and rejects hidden entries,
configured directory exclusions, symlinks and reparse points. Ignore files
apply from the selected project's root downward.

File requests use project-relative names and the standalone root selector `.`.
An explicit workspace ID binds a session to a directory and its path from the
startup root. Before a new file request reads source, the server checks the
directory identities along that path. An admitted operation keeps its project
handle for the rest of the request. The registry holds at most 64 projects.
`release_workspace` removes the session's reference immediately. A selected
subdirectory on Windows can still deny renames and deletion while a request
holds its handle. Shutdown releases all remaining registrations after draining
completed replies. The check budget includes worker queue time.
The directory walk applies scoped ignore and filter rules before reading source.
POSIX streams the first two directory levels and buffers deeper names within
the scan's entry limit. It closes the iterator before descending and verifies
each directory identity from the pinned root before resuming siblings.
Windows keeps the protected directory handles open during descent.
[Workspace inputs, filters and active limits](../user/tools.md#workspace-files)

POSIX resolves each workspace component relative to its parent and verifies
its type, device and inode. On Linux, the server first pins a candidate file
with `O_PATH | O_NOFOLLOW`. After verifying that it is the expected regular
file, it opens that descriptor for reading through the system procfs at
`/proc/self/fd`. File reads therefore require this procfs directory in Linux
containers as well. On other POSIX platforms the nonblocking data open precedes
the final identity check. There, restrict who can place device nodes in
mutable workspace directories or use a filesystem mounted with `nodev`.
Windows opens a single component relative to the parent handle with
`NtCreateFile` and `FILE_OPEN_REPARSE_POINT`. It checks disk type, attributes
and the normalized final handle name. Child handles deny concurrent write and
delete sharing during inspection. The file worker releases the source handle
as soon as reading finishes and parses the in-memory snapshot. The reader checks
the opened file's identity, size, modification and change times. At the end of
a POSIX read it compares that stamp with the entry in the pinned parent directory,
without following symlinks. On Windows the reader rechecks the protected handle.
If the file changed or was replaced, the reader retries once using the exact name.

The boundary applies to names resolved through the workspace handle. A regular
file can also have a hard link outside the workspace. POSIX traversal can
cross mount points, and an open directory handle continues to refer to that
directory if it moves. For untrusted workspace contents, restrict the server
account's read permissions and expose only the intended data through OS isolation.

The production executable must not invoke shells, git, compilers or other tools;
open outbound sockets; or write caches, indexes, logs, temporary files or state.
Diagnostics go to stderr. Build helpers may invoke build tools and write artifacts;
these are development operations, separate from server runtime behavior.


## Ignore decisions

Resolve rules from the workspace root to the candidate's parent. Use the exact
lowercase filenames on both platforms. Applying the same rules to tracked and
untracked files keeps searches reproducible without consulting a Git index,
global excludes or directories outside the workspace. Re-read rules on each
request and prune an ignored parent before opening its children. A rejected
single-file path yields an error. A scoped selector inside a pruned directory
contributes no candidates.

Keep request globs and ignore patterns independent. The former operate on
Unicode names. The latter follow Git 2.55.0 byte semantics, including escaping,
bracket classes and component-aware double stars. For example, a question mark
matches one UTF-8 byte in an ignore file, so it cannot match the whole character
é. Read LF, CRLF or an initial UTF-8 BOM. A malformed wildcard affects only
its own rule. Unreadable, NUL-containing, invalid UTF-8 or oversized ignore files skip
the subtree and mark a scoped search incomplete.

The matcher uses the existing bounded workspace reader, checks cancellation
and needs no Git subprocess at runtime. Compare isolated fixtures against
Git with case-sensitive matching and empty external exclude sources.
[Public filters and limits](../user/tools.md#workspace-files) · [Reference fixtures](../../tests/fixtures/workspace-ignore.json)

## Release package review

The process boundary includes Qt Core and its bundled dependencies. Windows
Qt imports Winsock and network management system DLLs. On Linux, Qt depends
on ICU and GLib. The v1.0.0 release traces exercised its five tools and recorded
one process, read-only source access and no network operations. The file
identity, replacement, cancellation, overload and repeated-request checks
cover the workspace and request boundaries exercised by the packaged server.
See the [acceptance evidence](release-evidence.md).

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
[Dependency audit](dependencies.md#reference-package-audit)
and [verification procedure](../user/install.md#verify-downloaded-packages).

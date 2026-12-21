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
On POSIX, unordered scans stream the first two directory levels and buffer
deeper names. Ordered scans for definitions, metrics and call graphs buffer
and sort names in each directory, starting at the root. Both modes respect
the scan's entry limit. For buffered directories the scanner closes the
iterator before descending and verifies directory identity from the pinned
root before resuming siblings.
Windows keeps the protected directory handles open during descent.
[Workspace inputs, filters and active limits](../user/tools.md#workspace-files)

POSIX resolves each workspace component relative to its parent and verifies
its type, device and inode. On Linux, the server first pins a candidate file
with `O_PATH | O_NOFOLLOW`. After verifying that it is the expected regular
file, it opens that descriptor for reading through the system procfs at
`/proc/self/fd`. A scan can reuse a verified procfs directory descriptor for
listed files until the walk ends. Every file still gets its own pinned and
readable descriptors and identity checks. File reads require this procfs
directory in Linux containers as well. On other POSIX platforms the nonblocking
data open precedes the final identity check. There, restrict who can place device nodes in
mutable workspace directories or use a filesystem mounted with `nodev`.
Windows opens a single component relative to the parent handle with
`NtCreateFile` and `FILE_OPEN_REPARSE_POINT`. It checks disk type and attributes
and compares the normalized NT device paths of the parent and opened child.
Sibling checks reuse the parent prefix only within one directory traversal.
Each child handle supplies its own normalized name. A mismatch triggers
a fresh parent lookup before the scanner classifies the entry.
Child handles deny concurrent write and delete sharing during inspection.
The file worker releases the source handle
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
on ICU and GLib. Exercise all eight tools and all sixteen grammars under
the [process trace](testing.md) on both platforms. Expect one process,
read-only source access and no network operations. The file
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

On 2026-12-19 an OSV commit lookup returned no entries for the seventeen
revisions in the vendored lock. Coverage varies by project and excludes
local changes. A separate lookup for Qt's embedded PCRE2 10.40 returned
four advisories. The reference executables are x64 and use Qt's 16-bit match
API. They omit the pcre2test tool (CVE-2022-41409) and the 32-bit build path
in CVE-2026-89158. Qt allocates fresh match data and leaves subject copying
disabled (CVE-2026-89161). The executable sets `QT_ENABLE_REGEXP_JIT=0`
before Qt initialization, overriding inherited values for the lifetime of
the process. This keeps glob matching off the JIT path (CVE-2026-103111).
TreeMCP accepts globs of up to 512 UTF-16 code units, rejects backslashes,
and converts each path component with Qt's wildcard converter. This grammar
cannot express the recursive captures required by the reported JIT issue.
Structural query predicates compare captures and literals. Reassess this
finding before accepting raw regular expressions or changing that conversion.
[Qt 6.4.1 matcher](https://github.com/qt/qtbase/blob/v6.4.1/src/corelib/text/qregularexpression.cpp)
and [PCRE2 JIT advisory](https://github.com/PCRE2Project/pcre2/security/advisories/GHSA-r9hj-j2rw-4q3m).

The package audit checks native imports and matches shipped libraries and
notices to their providers. The maintainer checks the GitHub attestation
against the expected repository, workflow, tag and commit before signing
the manifest locally. Each versioned installer pins the release public key
and tag, checks the detached signature over the exact manifest bytes and
verifies the selected archive digest before extraction. This requires a
trusted installer. Replacing the script could also replace its public key.
[Dependency audit](dependencies.md#reference-package-audit)
and [verification procedure](../user/install.md#verify-downloaded-packages).

## Runtime isolation policy

Keep OS-level sandboxing outside the executable. The internal workspace
boundary and resource limits remain mandatory in every deployment; they are
not a substitute for an operating-system security boundary.

| Deployment profile | Policy |
| --- | --- |
| Standard (default) | Run under a least-privilege account with only the required source and runtime access. No additional sandbox is required for supported normal operation. |
| Isolated (opt-in) | The operator supplies a container or OS policy with read-only source exposure, minimal filesystem access, network denial and process/memory limits. Deny child process creation where the platform profile supports it. |

### Linux reference container

The Linux package includes [a single-use OCI bundle generator](../../config/linux-isolated.py).
The tested host is Ubuntu 22.04 x86-64 with cgroup v2, seccomp, procfs
`subset=pid`, Python 3.10 and runc. The operator prepares a fresh bundle
in a private, trusted directory on a native Linux filesystem. Use a verified
package and a dedicated source tree readable by UID/GID 65534. Keep the
bundle and its parent directories outside the project and protected against
replacement. The privileged operator runs the runtime. Never grant an MCP
client unrestricted sudo or runc access.

```sh
package=/opt/treemcp
project=/srv/selected-source
bundle=/var/lib/treemcp/job-1
umask 022
python3 "$package/share/doc/treemcp/config/linux-isolated.py" "$package" "$project" "$bundle"
runc run --bundle "$bundle" treemcp-job-1
```

Connect the last command's stdin and stdout to the client. Use
`projectRoot: "/work"` inside this container. The generator copies the
package executable and libraries, plus the host glibc libraries and loader.
Regenerate after updates. Use a new bundle for each launch.

- The container has a read-only root and one read-only source bind at
  `/work` with `nosuid,nodev,noexec`. The private PID namespace has a
  read-only procfs with process entries including `/proc/self/fd`.
  Keep secrets and unrelated files out of the project. A bind mount
  exposes ignored files too. The host can still modify its own files.
- TreeMCP runs as 65534 with empty capabilities and no new privileges.
  A private network namespace and seccomp deny socket creation. Seccomp
  also denies fork, vfork and non-thread clone, and returns ENOSYS for
  clone3 so glibc can create worker threads with clone. Supply only stdio
  pipes, never inherited sockets or extra descriptors.
- Two workers use the default 8 MiB source limit. The cgroup allows
  1 GiB memory, zero swap, 24 tasks including threads and two CPUs of
  quota. The process has 512 descriptors and core dumps disabled.
  Exceeding an OS memory limit can terminate the server.
- The host kernel and runtime remain trusted. The syscall filter denies
  selected operations and allows others by default. It neither prevents
  replacing the process image nor isolates a compromised host.
  Review [OCI Linux configuration](https://github.com/opencontainers/runtime-spec/blob/main/config-linux.md)
  and [clone flags](https://man7.org/linux/man-pages/man2/clone.2.html)
  before changing the profile.

### Windows least privilege

Use a dedicated standard account without administrative privileges or
unnecessary group memberships. Grant read and execute access to the
trusted package and its DLLs, list and traverse access to required
directories and read access to selected sources. Remove effective write,
modify and delete grants on these trees, including inherited group grants.
Keep the working directory outside writable source or download directories.
Inspect ACLs with [icacls](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls)
and check effective access as the intended account. On disposable files
verify that opening source for append and creating a sibling both fail,
then verify a successful search. Avoid applying blanket denies to a live
checkout. Keep secrets outside the account's readable scope.

The Windows test exercises actual ACL denials for source and working
directory writes. It establishes no network, child-process or process-memory
confinement. Windows has no qualified isolated profile.
[Local verification](release-evidence.md#stage-86-runtime-limits)

## Source-file size policy

`--max-file-size BYTES` accepts one decimal value in 8388608 through
33554432, inclusive. The default remains 8388608. MCP and CLI use the
same startup policy for project roots, selected subprojects, queued reads
and changed-read retries. Tool arguments cannot override the cap.
[Source limits](../user/tools.md#workspace-source-size)

The separate [parser and admission budgets](architecture.md#admission-and-resource-accounting)
still apply. Keep the 512 KiB inline limit, 64 KiB ignore and query limits,
transport bounds and reply budgets independent. Requalify any increase
with concurrent dense trees, cancellation and overload recovery.

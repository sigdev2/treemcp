# Architecture and design decisions

TreeMCP is a read-only stdio service. A request must see edits made since
the preceding call. Coherence is per opened file. A search across several
files can observe them at different times.

| Decision | Reason and consequence |
| --- | --- |
| Compile the parsers into the executable | A checkout builds offline and a deployment uses reviewed grammar revisions. Each new grammar needs a license, a pin and a compatibility test. [Dependency updates](dependencies.md) |
| Use Tree-sitter S-expressions for validation, single and batch search | All three agree on node types, captures and ranges. The application validates and evaluates the supported predicates explicitly. [Public query contract](../user/tools.md#search-a-project) |
| Keep workspace data within one request | Each search opens files and builds fresh trees. One batch may share reads and parses across its items. Only immutable configuration, grammar metadata, schemas and reset worker parsers can persist alongside session bookkeeping. |
| Use C++20 and Qt Core with native platform I/O | The Qt event loop keeps control messages responsive. Windows and POSIX need different handle operations to enforce the same workspace boundary. The executable runs without subprocesses, network access or persistent writes. [Workspace boundary](security.md) |
| Use one publication point | Workers prepare complete reply lines. The main thread orders cancellation, deadline checks and publication. A dedicated writer keeps a slow client off the event loop. MCP and the CLI use the same tool runner and active schemas. [Wire contract](protocol.md) |

## A request through the server

```mermaid
flowchart LR
    I[Stdin reader] --> M[Qt event loop]
    M -->|Single request| P[Worker pool]
    M -->|Batch or parallel scope| C[Coordinator]
    C -->|Opened files| P
    P -->|File results| C
    P -->|Single result| M
    C -->|Reduced result| M
    M -->|Published replies| O[Stdout writer]
```

**Admission and fairness.** With W workers, the session admits at most
`W + max(32, 4 × W)` searches and four times that number in cost units.
Charge one unit per request, one per full 64 KiB of input, three for a path
scope and one per batch item. Count completed replies awaiting publication.
A queued single releases admission on cancellation. Running work holds it
until cleanup.

The session reserves output space for each admitted job until publication
or cancellation. A single reserves 1 MiB, a batch its `maxResponseBytes`,
and a workspace check 64 KiB. The combined reservations and queued output
leave 2 MiB of the 16 MiB writer limit for control messages and errors.
When space runs low, new calls and catalog requests receive `-32001`.
On POSIX, admission also accounts for the soft descriptor limit, registered
directories, outstanding file jobs and active directory walks.

Coordinators wait outside the pool to avoid starving their own file jobs.
One batch and, with W ≥ 2, one parallel scoped search can have coordinators.
Additional scoped searches use the sequential path. The two FIFO queues
alternate single requests and file jobs. At most W file jobs can be outstanding
across both coordinators. When both are active, reserve one worker for singles
as file jobs finish. A coordinator may hold one extra open file while waiting.

**Ordering and budgets.** A scoped single search merges file results and
diagnostics in discovery order. It stops once it can prove that one more match
would exceed the budget. Limit speculation to W pending files (two for a match
limit of four or less) and 240 KiB of entries per file. On POSIX, an idle slot
can be borrowed for a small file when no earlier results await merging.

A batch compiles each valid query once, reads each eligible file once (apart
from a changed-read retry), and builds one tree per required file/grammar pair.
The file worker owns its buffer, trees and cursors. It flushes up to 16 matches
or 64 KiB at a time into ordered per-item sets. Evict the last match of an
overflowing item, then the last match of the lowest-priority item on global
overflow. This preserves the same bounded selection at any worker count.
Each item keeps its ordered prefix through the first match whose cumulative
capture text alone fills the response budget in the two wire representations.
Count the remaining matches toward the limits without storing their payloads.
Keep separate prefixes because a higher-priority item can replace a large
match with a smaller one, leaving room for later items.
Charge the entire reply, including escaped text content, envelope and newline.
[Batch ordering and limits](../user/tools.md#batch-search)

**Cancellation and shutdown.** The deadline starts at receipt of the full
frame. Check through queueing, traversal, reads, parsing, matching and
publication. Native I/O and bounded query compilation can delay observation.
When finalizing a batch, check between matches against the later of the request
deadline and 5 ms after finalization started. A batch that crosses the request
deadline during this step reports its retained prefix as incomplete. If the
deadline passes after the reply is ready, the session gives the retained batch
to a worker to encode the updated flags. The main thread can still accept a
cancellation until it publishes the updated reply.
Cancelling a queued final encoding removes the job and frees the batch slot
immediately.
Cancellation can interrupt that step. Each coordinator cancels and joins its
own children before returning.

At EOF, close admission, cancel unfinished work, join workers and drain
completed replies. Limit pending output to 16 MiB including the current record.
Overflow or one second without a completed write during the EOF drain fails
the transport. The session keeps up to 16,384 admitted IDs to reject reuse.

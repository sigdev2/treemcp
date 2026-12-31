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
Charge the normalized operation before queueing. A workspace check or
validation costs 1 unit, an inline or single file costs 2, a scope costs 4,
a batch costs 6 and a call or module graph costs 12. Add one per query or normalized
definition kind, one per full 64 KiB of incoming frame and, for workspace
source calls, one per additional started 8 MiB of the configured file cap.
A graph replaces the scope charge. Count completed replies awaiting publication.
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
limit of four or less) and 240 KiB of entries per file. On POSIX with multiple
workers, a coordinator can borrow an idle slot for files under 64 bytes.
A scoped single must have no earlier results awaiting merge. A batch must
have at most two queries. A one-worker batch can borrow a slot for files
under 1 KiB at any query count. The scheduler checks capacity and waiting
work before lending a slot.
The size at open time is only a hint. Each read checks the current stamp.

A batch compiles each valid query once, reads each eligible file once (apart
from a changed-read retry), and builds one tree per required file/grammar pair.
The file worker owns its buffer, trees and cursors. Sequential walks can
reuse a cursor within the request. Each execution resets the traversal,
captures and match limit flags. Repeated captures use a separate cursor.
The worker flushes up to 16 matches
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

## File skeletons

The `outline` operation uses the single-input admission path, workspace reader and
one request-local parse. All sixteen grammars expose skeleton and graph
support through discovery. `DeclarationWalker` follows declaration fields and walks header tokens
up to the grammar's body boundary. It visits Python blocks for nested
definitions and C++ declaration lists for members. A scope carries the
parent entry index and qualified spelling. A template or decorator wrapper
supplies the range start. `OutlineBuilder` assigns indices to emitted entries
and accounts for their serialized size. Other consumers use a declaration
stream with an optional filter before signature rendering. The walker
returns the first extraction issue directly. No symbol table survives the call.

`GrammarRules` maps Ruby, Kotlin, Swift, PHP, Haskell, Zig and C# syntax
to names, receivers, bodies and header boundaries. The same declaration
stream supplies graph roots, definition ranges, selected source, outlines and metrics.
For Haskell, a cursor groups consecutive equations under their common
parent. Consumers borrow the equation nodes for one callback and keep
only the combined range and any request-local graph records afterwards.
Each equation gets a separate scope for parameters and local bindings.

Bound traversal, name resolution and signature walks to 96 levels each.
Skip names that cannot be represented within 1,024 UTF-8 bytes and mark
extraction incomplete. Report the first extraction issue for each affected
file within the diagnostic budget. Limit signature buffers while appending complete
UTF-8 characters. Reuse the 240 KiB serialized entry budget and final 1 MiB
wire check. Cancellation and deadline expiry follow the single-call policy.
[Result contract](../user/tools.md#outline-a-file)

## Call graphs

A `callers`, `callees`, `tests`, `repository_map` or `dependencies` search
occupies one worker and the session's graph slot until publication or cleanup. It uses the same deadline, cancellation and wire checks as a single
search. The scanner orders directory entries for graphs, definitions, references and metrics
within the existing scan-wide entry limit. Read the root first and skip that exact
relative path in the filtered traversal.

For each parse, the declaration walker passes function locations, body handles
and C++ field names to the collector. In a second walk, `GraphCollector` tracks
the enclosing function and lexical scope. `GraphBindings` records imports and
the byte at which each binding takes effect. `GraphIndex` owns the records
and their memory budget. An unvisited indexed body makes the result partial.
Release the source and tree before reading the next file.
Only bounded strings, ranges and indices survive into resolution. Cap the
index at 16,384 definitions, 65,536 sites and an 8 MiB accounting budget
charging 192 bytes per file, definition, additional lexical scope, binding
or site plus its UTF-16 text. Charge file paths twice to allow for a module
name. Refuse the next record before appending it and mark the result partial
with limit `index`.
Actual container overhead, resolution tables and the current parse can add
to this estimate. [Measurements](release-evidence.md#stage-86-runtime-limits)

After collection, `GraphResolver` builds lookup tables and resolves each
site from the innermost scope outwards. A Python import owns the dotted
module paths bound to its root name. Replacing that binding discards the
paths together. Each PHP namespace block keeps separate alias tables for
functions and for classes or namespaces. PHP lookup uses the block's
namespace prefix even inside class methods.

The declaration supplies the local name boundary, since a C++ conversion
type can itself contain `::`.
Exclude anonymous function bodies from the enclosing function's calls and complexity. Group candidates by lexical scope, file,
module or package. Keep exact script paths and extensionless module stems
in separate lookup tables. Resolve once, then scan sites in stable order
for each breadth-first level. A node index
also marks a visited definition. Incoming and outgoing traversals share
the same directed edges and never follow unresolved or ambiguous sites.

For a change review, validate the entire list before opening the project.
Map selectors and byte intervals while their defining file's tree is
alive. Reuse the result of identical changes. When signatures or overloads
need a second declaration pass, share it across selectors for that file.
Seed one reverse breadth-first search with the distinct mapped
definitions in input order. Store the first incoming edge for each newly
discovered definition. Charge the node, its route, a new affected path
and the edge against the same output budget before exposing them.

Test and impact searches give recognized framework callbacks and Zig test
blocks their own caller nodes. These nodes cannot resolve as named callees.
Keep the production graph intact, then select tests with a path to the root.
Name and file hints consume remaining space after traversal and cannot
extend a path. Ordinary calls keep their original closure boundaries.

All analysis data belongs to this request. [Resolution and limits](../user/tools.md#trace-callers-and-callees)

## Planned search

The CLI maps `search` options to the same fields as `call symbol_search`.
Both use the MCP descriptor with the transport-only `projectRoot` removed.
The CLI writes the compact JSON already prepared for the MCP text content.
The complete MCP response still determines the response byte limit.
The MCP worker resolves the root per call without modifying the workspace
registry used by custom queries.
`SearchCatalog` describes operations, input shapes, applicable flags,
defaults and scheduling cost. At startup it checks each default, including
operation-specific values, against the embedded schema. The CLI uses the
same flag descriptors.
`LanguageRegistry` lists supported operations and kinds explicitly for
each grammar. Discovery and validation use that same selection.
`SearchPlan::prepare` checks cross-field constraints, normalizes defaults
and assigns a strategy. A multi-change request infers a single grammar
before checking every file, preserving the original change order.
Execution dispatches by operation. The strategy
names in a definitions plan describe one or several built-in searches.
The collector shares one parse across all kinds. `SearchResult` assembles
the status, next action and evidence after execution. MCP schedules
previews and searches. Both omit the absolute root from visible output. A dry run checks the syntax
of the MCP root and skips workspace resolution and graph reservation.
The worker compiles filters once, checking cancellation and the deadline
between patterns. It returns the plan for a dry run or passes the compiled
filters to the scanner for a live request.

The [definition templates](../user/tools.md#find-definitions-by-name)
combine fixed single-capture queries and a streaming visitor over the
outline extractor. Compact Python function and class searches keep the
8.5 queries. Other declaration templates share lexical names, declarator
handling and signature rendering with outlines. `DefinitionQueries` lazily
compiles immutable spelling queries keyed by grammar and fixed template.
Both `definitions` and `source` reuse these queries across files and requests.
Concurrent first callers may compile independently. Only successful results
are retained. Filters, cursors and matches stay local to a request.
Literal name tests run against the full capture
or extracted name before result limits. No client text enters a template.
Local prefixes use the same spelling path. Owner and qualified names
select the declaration visitor, which compares the full lexical path
before rendering signatures. Filtered parents still qualify their children.

`Documentation` examines a declaration's preceding syntax or the first
Python statement only on request. Within one tree it remembers the last
declaration and its leading comment range, including an empty range.
Sibling declarators share that lookup but keep their own name ranges.
The missing filter runs before the entry budget. An omitted parent
has no output index. Syntax errors
suppress missing claims across the file. Documentation and declaration
source share the UTF-8 and CRLF prefix calculation.

[References](../user/tools.md#find-identifier-occurrences) use the
same selection and scan loop. A single tree cursor tracks ancestor nodes
and import context, looking up field names only for matching identifiers.
Role classification reads the same ancestor stack to identify a call
target or binding.
The syntax walk keeps at most 200 matches.
The declaration visitor annotates those positions on the same tree,
using source order to restrict each interval search. It continues beyond
the last match to report later extraction issues. The 160 KiB list
contains syntax roles only. Clients need the graph for resolved calls.

One worker traverses the files in order. Every kind shares each tree.
Charge one item per selected kind, up to the grammar's advertised set
and the configured batch limit. Each kind has its own count and status.
End the scan when all kinds have exhausted their result budgets or failed.
A count equal to the limit still needs an extra match to prove clipping.
Truncating a name or signature leaves the group open.
The result reserves 160 KiB for matches. `ScanMetadata` shares the same
accounting across definitions, metrics, references, call graphs and module
searches. Each scanned path costs its UTF-8 length plus four bytes for a
compact single-element JSON array. The list keeps the longest prefix
within 32 KiB. Up to 16 diagnostics share 16 KiB. Exhausting either
metadata budget leaves the scan running.

`node_at` uses the single-file path and startup coordinate ceiling.
Validate the byte boundary on the original UTF-8 buffer, then descend
one tree cursor toward that byte. Keep at most the selected node and
32 named ancestors. A 512-level safety stop suppresses the selection.
Read children only on request and extract text only for the selected
node. [Position and limit rules](../user/tools.md#inspect-a-syntax-node)

[Metrics](../user/tools.md#measure-source-code) share the definitions scan.
A cursor streams comment ranges into a line counter. The outline visitor
lends each named declaration and body to a second walk that skips nested
callables. Keep only running sums, maxima, traversal state and bounded
display lists. The existing decision predicate also feeds optional
per-function counts by named node type. Apply all thresholds after
updating maxima and before charging display limits. Detail clipping
never stops aggregation. Query explanations
inspect the same validated `TSQuery` before it leaves the worker. They
create no match cursor and open no source.

Outlines and source selections reuse the skeleton extractor. `FileGroup` groups ordered items
first by path and then by grammar. It releases the current tree before
another parse and the source before another read. Repeated items share
the extracted outline. The group charges each returned list against
192 KiB and reuses the extractor's byte count for lists that fit.
For source it charges each serialized result including escaped text and
candidate headers. An entire row must fit. The remaining rows are marked
skipped in their original positions.
A preview opens no files. `totalsOnly` skips the per-file metrics list
while keeping the same analysis, diagnostics and scan accounting.

`Repository` uses the ordered scope scanner for both module operations.
It parses a starting file first for dependencies and skips that path
during scope traversal. Each tree feeds `ModuleImports` and, for maps or
declaration-based resolution, the existing declaration visitor.
`ModulePaths` supplies Python module names and script path rules to both
the call index and the module index. Python lookup keys omit spacing and
explicit line continuations while retaining relative import dots. Only
Python treats `__init__` as the enclosing package. Rust calls use the
file stem and Zig imports use the exact relative path with its extension.
`GrammarRules::javaName` collects the identifiers and dots of a Java
package or import for lookup. Import evidence preserves the source
spelling and byte range. Go providers and directory counts use `.`
for the project root. Keep only bounded provider keys,
spelling ranges, counts and ranked evidence. Resolve after the scan,
then build the adjacency list for the requested direction or count
distinct importing files. `RustModules` links file-backed modules before
resolving `crate::` and `super::` paths. A declared parent takes precedence
over a sibling inferred from a standalone crate. No module lookup opens
another path.

The map ranks directory and importer counts after collection. A partial
sort compares the stored counts directly, breaking ties by ascending path.
Only the requested prefix needs sorting. Totals still cover all scanned
modules.

Call traces and module searches share the graph admission slot. `DeclarationSelector` matches
qualified names and declaration offsets from eligible candidates before
rendering any signatures needed to disambiguate them. A unique definition
needs no outline. For signature selection and ambiguous names the graph
compares streamed declarations with indexed offsets on the same root tree. Only the displayed candidate list has an
eight-entry limit. An incomplete candidate set cannot select an overload.
The selected definition ID roots traversal over the requested paths.

`DeclarationSource` uses the same selector validation, signature comparison
and candidate format. It streams all requested selectors over one tree,
using the definition kind rules and the same spelling queries as definitions.
For query-based bindings, a sorted map holds up to 4,096 matching name
offsets. As the extractor enters nested declarations, it updates the owner
of each enclosed binding. Each selector retains one possible range and at
most eight candidate headers. The traversal continues past the display
limit to verify uniqueness. An incomplete selection withholds the body.
After selection, extend the syntax range to attached wrappers, retain
the original start as an accepted selector and copy a bounded UTF-8
prefix directly from the input. The text end uses LF rows and byte columns.

Clients can start the executable as a direct stdio MCP server or run a
one-shot CLI search with its own project root. Neither interface depends
on the other. Project selection and search semantics must work across
clients. OpenCode is the current test client.

## Decisions for post-MVP tools

The following decisions apply to stages 8–10. See the [roadmap](roadmap.md)
for implementation status.

### Scope and request-local analysis

- Keep the production executable read-only and Tree-sitter-based. Do not add
  compiler or LSP backends, source rewriting or renaming. External processes
  and network access remain prohibited. New runtime dependencies require a
  separate architecture review.
- Do not persist source, trees, symbol tables, graph data, results or workload
  statistics across requests. Reuse reads, parses and analysis structures
  within a request when possible; release them on completion or cancellation.
  Immutable grammar metadata and bundled templates are not workspace caches.
- Use the same runner, workspace checks and strict argument schemas in MCP and
  CLI. Use zero-based UTF-8 byte positions.
  Advertise supported tool/grammar combinations and reject unsupported ones.
- Resolve call edges using syntax, lexical scope, explicit qualification and
  supported import rules. Do not infer compiler-level binding, overload
  resolution or runtime dispatch from spelling alone. Distinguish supported
  resolutions, ambiguous candidates and unresolved call sites; report scope
  and completeness. Document the rules per grammar.
- Bundle versioned, reviewed `symbol_search` templates with the executable.
  Select templates by grammar and symbol kind; bind names as data rather than
  interpolating arbitrary query fragments. Do not load user-supplied templates.
- Compute `symbol_search` metrics and `query_validate` explanations deterministically. Document
  grammar-specific metrics and unsupported cases. Query explanations use the
  existing query compiler and predicate contract. Static complexity warnings are heuristic.

### Admission and resource accounting

Retain the existing worker pool, coordinator model, admission limits and
fairness policy. Extend the current cost formula with fixed, reviewed workload
classes instead of introducing another scheduler. Classify a request by its
actual arguments and declared bounds, not just its tool name.

| Workload | Examples |
| --- | --- |
| Catalog/control | `languages` (retain existing control handling) |
| Query-only | `query_validate` with or without explanation |
| Single input | `syntax_tree`, `node_at`, outlines, single-file metrics and searches |
| Scoped scan | Scoped `structural_search`, `symbol_search` including metrics, grouped outlines and source with one additional unit per item |
| Heavy aggregation | `batch_search`, call traces, repository maps and dependency searches |

Each file job occupies one of W worker slots, including an inline loan to
a coordinator. Keep one source and one current grammar tree per slot.
A growth probe uses one extra byte in the source buffer. Reject a changed
length before growing the source array. Tree-sitter allocator hooks count
cumulative requests during each parse, including scanner state, dynamic
scanner buffers and the full new size on reallocation. Freeing memory does
not refund the allowance. All grammar libraries use the runtime hooks. At 192 MiB, stop at the next parser checkpoint and discard
even a tree returned before the next checkpoint. Discard a completed tree
if cancellation or the deadline intervened. Reset the per-thread counter
on every exit. The allowance excludes stack and static storage, previously
retained capacity, Qt objects, allocator overhead and allocations outside
the active parse. A checkpoint can follow an overshoot. An overflowing
calloc request or actual allocation failure aborts the process under the
Tree-sitter allocator contract. See [failure tests](hardening.md#scanner-and-process-limits). On glibc,
after a budget refusal destroys the tree and parser, call `malloc_trim(0)`
to return unused pages in worker arenas. This can add latency to rejected
parses. The allocator determines how much memory it can release. Use OS
limits for a hard process ceiling.

For inputs up to 4 KiB a thread can reuse one parser. The pinned runtime
resets it and destroys the external scanner after a successful parse.
Every parse starts with fresh input and no previous tree. Drop the parser
on failure, cancellation, larger input or after its cumulative allocation
requests exceed 1 MiB. The per-parse budget starts anew for every file.

The weights above and memory limits follow the
[calibration procedure](search-performance.md#calibrate-admission-and-memory-budgets).
Keep values fixed in the implementation for a given release; do not add
adaptive scheduling, per-user weight settings or persistent profiling.

Bound both individual requests and concurrent aggregate work. Account for
source buffers, parser allocations, retained results and pending output; a
serialized response limit alone is not a memory budget. Reserve capacity before
admitting or expanding expensive work. Use deterministic caps on intermediate
graph definitions, call sites, nodes, edges and bytes, with bounded concurrent
coordinators and cancellation-aware cleanup. Keep short requests and protocol
control responsive under heavy load. Report overload or partial work using the
appropriate existing error and completion semantics. A larger operator-selected
file limit must be included in the same resource accounting.

### Result limits instead of pagination

Do not implement offset-based pagination, continuation cursors or server-side
snapshots. Repeated calls examine current files, not an earlier result set.
Clients narrow scope, names, grammar, filters or graph depth, or partition the
search into independent requests. Each new tool must define its ordering and
limits and distinguish clipped output from unfinished work and syntax recovery.
Do not claim that an empty or partial result proves project-wide absence.

---
name: structural-search
description: Use TreeMCP to outline a file's API, find syntax patterns, trace callers and callees or follow a call chain in source code.
---

## Choose the smallest search that answers the question

Use the tools and limits advertised by the configured TreeMCP server. In
OpenCode the tool names usually start with `treemcp_`. Check `languages` when
unsure of grammar IDs, extensions or per-language `file_skeleton` and
`call_graph` support. Report unsupported combinations. For shared `.h` files
choose `c` or `cpp` from the project or user request. If unclear, ask or
report both interpretations separately.

| Question | First action after workspace selection | Follow-up |
| --- | --- | --- |
| What API does this file expose? | Call `file_skeleton` with one relative `path` and explicit `language`. | Stop if signatures suffice. The outline can include private and nested declarations. For implementation details use a focused capture or read just the chosen range in the client. |
| Where does this syntax occur? | Use one `structural_search` with the smallest useful capture, e.g. `(function_definition name: (identifier) @name)` for Python. | If unsure of the grammar, inspect a shallow `syntax_tree` and check the query with `query_validate` before searching. |
| Where do several independent patterns occur in the same files? | Use one `batch_search` with shared `paths` and filters, a unique `id` and explicit `language` per query. | Split different scopes. Check each item and retry only the ones needing correction. |
| Who calls this method? What does it call? | Use `call_graph` with `direction` set to `callers` or `callees` and `depth: 1`. | Select an unknown or ambiguous root from its skeleton first. Inspect ambiguous call sites before attributing a target. |
| How does execution reach another function? | Use a bounded `call_graph` from a known endpoint, e.g. `depth: 2` with `callees` from the start or `callers` from the destination. | Follow supported edges until answered or evidence runs out. Widen scope or depth only if a reported boundary affects the answer. |

Use a small match budget. Use `path` for one file and `paths` for a filtered scope. In a graph, `path`
selects the root file. Add `paths` for cross-file lookup, e.g. `["modules"]`
for that directory or `["."]` for the selected project.

Only independent Tree-sitter queries belong in `batch_search`. For a dependent
graph, wait for `file_skeleton`, choose the function definition by signature
and copy its `qualifiedName` and `range.startByte` into `qualifiedName` and
`startByte` with the same grammar, path and project. Refresh a stale selection
after edits. A known unique definition needs only its qualified name and file
in the chosen grammar. For example arguments or help interpreting a caller
scan, see [worked MCP calls](references/workflows.md).

## Select the workspace and transport

Get the absolute editor project root even if the shell is in a subdirectory.
If several projects could own the task or only a nested directory is known,
ask which root to use before reading files. Inline `source`, `languages` and
`query_validate` need no workspace check or ID.

Before the first MCP file call, send that absolute `projectRoot` to
`check_workspace` and wait for its result.

| Result | Next action |
| --- | --- |
| `matches: true` with a nonempty string `workspaceId` | Call the selected MCP tool. Pass that ID at the top level of each file call, once per batch. |
| `{"matches":false}`, missing check or required MCP tool, or lost connection (even after a successful check) | **Call `read` next** on the installed [CLI guide](references/cli-call.md). Wait for it before any shell command. |
| Check error, malformed result or conflicting text and structured data | Report the error and stop. |

Keep each result with its original connection and root. Recheck on project
switch or reconnect. For `_meta["treemcp/errorCode"] == "invalid_workspace_id"`
(text: `Unknown or stale workspaceId. Call check_workspace again.`), recheck
the original root once and follow the table. Retry with the new ID on a
match. Report a second ID failure.

### CLI fallback

`Connection closed` and `MCP server process exited` both mean connection loss.
Read `references/cli-call.md` relative to the loaded skill directory, normally
`<projectRoot>/.opencode/skills/structural-search/references/cli-call.md`.
Use the guide's stdin syntax with the configured executable, options and
original editor root. Drop `workspaceId`, preserve selectors, filters and
limits, and stay on CLI for this search. If execution is denied, launch fails
or the command exits nonzero, quote the first diagnostic and stop.

## Report the evidence and its limits

- Stay on the current transport for permission, capacity, path and query
  errors, empty results and partial scans. Report a rejected path with its
  error and stop that search. A different path requires a new request.
  For a query diagnostic inspect the node or correct the query before retrying.
  `byteOffset` counts UTF-8 bytes.
- Check request diagnostics, `deadlineExceeded` and each batch item's `error`.
  Check `truncated` (clipped output or a limit), `incomplete` (unfinished work)
  and `hasSyntaxErrors` (parser recovery) on the result and individual items.
  Qualify absence by the eligible inputs actually examined.
- For graphs check `scope` and follow only `edges`. Even for incoming searches,
  `caller` and `callee` index `nodes` in call order. The edge range belongs to
  the caller. Keep `ambiguous` candidates and `unresolved` sites separate.
  A matching method name alone cannot establish dynamic dispatch.
- Cite the path and source evidence. Rows and UTF-8 byte columns start at zero,
  ends are exclusive. Row 1 means editor line 2. An empty `captures` array
  gives no position. Use an explicit capture for locations.

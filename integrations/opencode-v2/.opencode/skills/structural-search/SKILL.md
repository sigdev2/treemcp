---
name: structural-search
description: Use TreeMCP for source definitions, file APIs, syntax patterns, callers, callees and call chains. Includes CLI fallback when MCP is unavailable.
---

# TreeMCP source lookup

**No project selected? Stop here.** If several editor projects could own
the file, ask “Which editor project root should I use?” and wait. Make no
tool calls, including read or check_workspace. The working directory cannot
choose between open projects.

Use the absolute editor project root, even from a subdirectory. Use
project-relative file paths. Skip directory listings and grep.
Inline source, languages and query_validate need no workspace check or ID.

## First action for files

- Connected MCP → call `treemcp_check_workspace` with projectRoot. Wait for
  matches=true and a nonempty string workspaceId. Pass it at the top level
  of each file call, once per batch. Use the advertised tool names
  (usually prefixed with `treemcp_`).
- **Check errors stop the search.** If check_workspace fails, including
  “Structured content does not match the tool's output schema” or capacity
  errors, report the failure immediately. No retries, CLI or other tools.
  Also stop on malformed or conflicting results such as a missing ID on
  a match or an ID on a mismatch.
- Disabled MCP, missing required tool, a valid `{"matches":false}` or connection loss
  (`Connection closed`, `MCP server process exited`) → **read the installed
  [CLI guide](references/cli-call.md) first**. For a project install use
  `{"path":".opencode/skills/structural-search/references/cli-call.md"}`
  under the editor root. Wait for the guide before shell. Stay on CLI
  for this lookup, with the original root and no workspaceId.
- Recheck on project change or reconnect. For invalid_workspace_id
  (`Unknown or stale workspaceId`) check the original root once more.
  Retry on match with the new ID. On mismatch read the CLI guide.
  Report a second ID failure and stop.

## Choose one plan after setup

For a known pattern or definition, make **one TreeMCP call after setup**.
Substitute real paths and names. Follow explicit user requests for a
different method. Do not run a second tool to verify a complete result.

### File API or signatures → file_skeleton only

`{"language":"python","path":"lib/util.py"}`

The outline covers classes, functions and methods. For Python module
functions report public top-level declarations (parent null), copying each
signature with annotations and range.startRow. If incomplete, truncated,
hasSyntaxErrors and signatureTruncated are all false, **return the answer
immediately**, even for one entry. No structural_search or source read
is needed. Describe declared API only. Inspect a focused range if the
question requires implementation details or explicit export rules.

### Definitions by pattern → structural_search or batch_search

**Find the Python function defined in a file** → structural_search for
names and locations. Use path for one file.
`{"path":"lib/util.py","language":"python","query":"(function_definition name: (identifier) @name)"}`

Same pattern across a directory → one structural_search with paths.
`{"paths":["lib"],"language":"python","query":"(function_definition name: (identifier) @name)"}`
This Python query includes methods and async functions.

Several independent patterns in the same scope → one batch_search.
`{"paths":["lib"],"queries":[{"id":"classes","language":"python","query":"(class_definition name: (identifier) @name)"},{"id":"functions","language":"python","query":"(function_definition name: (identifier) @name)"}]}`
Share paths and filters. Give each query a unique ID and language. Split
different scopes. Check each item for errors and coverage.

For these Python inventories capture only identifiers. End the query at
`@name)`. An outer capture would return bodies. Return the names and capture
locations grouped as requested. “Include methods” means keep them in the
function list. Name captures alone cannot establish ownership or absence
of methods. Stop here unless the user asks for enclosing types.

### Calls from a named function → call_graph directly

Given a function and file, the graph resolves the root itself. Use the
supplied name as qualifiedName. Skip file_skeleton and omit startByte.

**Direct calls** → one outgoing graph. Add the confirmed workspaceId on MCP.
`{"language":"cpp","path":"app/main.cpp","paths":["app"],"qualifiedName":"main","direction":"callees","depth":1}`

**Two-hop chain** → change depth to 2 in that same request. Start at
the first function. Skip outlines of both endpoints.

### Who calls a known method → call_graph directly

Include both path (definition) and paths (scope, e.g. `["."]` for the project).
For a budget of one file including the root use
`{"language":"cpp","path":"app/widget.h","paths":["app"],"qualifiedName":"Widget::show","direction":"callers","depth":1,"maxFiles":1}`
Omit maxFiles unless limiting coverage.

### Which definition matches a signature, then who calls it → two calls

1. For selection by return type or parameters, use file_skeleton on the
   defining file, e.g. `{"language":"cpp","path":"app/widget.h"}`.
   Wait for the result. The signatures already contain the types.
2. Select the matching function entry. Copy **both** qualifiedName and
   range.startByte into call_graph. For example, if its range starts at byte 86
   use
   `{"language":"cpp","path":"app/widget.h","paths":["app"],"qualifiedName":"Widget::show","startByte":86,"direction":"callers","depth":1}`

Before sending the graph after a skeleton, check that **startByte is present**
at the top level, even when qualifiedName looks unique. Refresh after edits.

### Read the graph

Resolve both edge indices in nodes. Report caller → callee at
`nodes[caller].path:edge.range.startRow`. Copy the edge row unchanged
for zero-based citations. Use nodes[0] for the root
definition. Cite ambiguous and unresolved sites separately. A dynamic site
alone proves neither a target nor virtual dispatch. Report actual scope
without guessing about skipped files. For example, “UI::show at app/ui.h:8.
Partial scan of this header only. No callers found there. Other files may
contain callers.”

## Evidence and exceptions

- Copy range.startRow for zero-based citations. Row 0 stays 0. Subtract
  one from the editor's one-based line numbers when using read.
  Columns count UTF-8 bytes and ends are exclusive. Empty captures lack positions.
- Check diagnostics, deadlineExceeded, incomplete, truncated, signatureTruncated
  and hasSyntaxErrors. Limit claims to observed evidence. Stay on the same
  transport for partial or empty results and tool errors. Respect budgets.
- Check languages for support. Resolve .h from context or ask. For unfamiliar
  patterns inspect a shallow syntax_tree and use query_validate. Correct query
  errors at byteOffset and retry only affected queries. For rejected paths,
  permission or capacity errors, quote the first diagnostic immediately.
  Make no further calls, including cleanup.
- See [worked calls](references/workflows.md) for more examples.

## Before calling a tool

- For MCP file calls, check that the JSON contains the workspaceId from
  this project's check_workspace, including on multi-hop graphs.
- Keep the workspace ID for the next question. **Do not call
  treemcp_release_workspace after a lookup.** Release a project only when
  closing it. After a complete result, the next step is the final answer.
- Before a file lookup with MCP disabled, the first tool must be `read`
  on the skill's `references/cli-call.md`. Wait for it before using shell.

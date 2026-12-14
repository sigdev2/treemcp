---
name: structural-search
description: Find declarations, calls and other syntax patterns with TreeMCP when searching source files by their code structure.
---

## Choose a project before reading files

Get the absolute project root from the editor, even when the shell is in a
subdirectory. If several projects could own the task or only a nested working
directory is known, ask which root to use before reading files.

Before `file_skeleton`, `call_graph`, `syntax_tree(path)`, `structural_search(path or paths)` or `batch_search`,
call `check_workspace` with that absolute `projectRoot`. Wait for its result.

| Result | Next action |
| --- | --- |
| `{"matches":false}`, tool absent, or MCP disconnected | **Call `read` next** on `<projectRoot>/.opencode/skills/structural-search/references/cli-call.md`. Wait for the [CLI guide](references/cli-call.md) before any shell command. |
| `matches: true` with a nonempty string `workspaceId` | Call the **MCP tool** next. Pass that ID at the top level of each file call. One ID covers the entire batch. |
| Check error, malformed result, or contradictory text and structured data | Report the error and stop. |

### Connection closed

If a tool reports `Connection closed` or `MCP server process exited`, even
after a successful workspace check, **call `read` next** on
`<projectRoot>/.opencode/skills/structural-search/references/cli-call.md`.

Use the original absolute editor root. Discard the disconnected session's ID.
Only use shell to run TreeMCP after reading the guide.

After reading the guide, use its stdin syntax with the configured executable
and the editor's absolute root. Keep the same selectors, filters and limits.
Remove `workspaceId`. Stay on CLI for this search. If the shell denies execution,
launch fails or the command exits nonzero, quote the first diagnostic and stop.

Keep each check result with the requesting connection and root, even if the
editor switches while a check is pending. Check again on a switch or reconnect.
For `_meta["treemcp/errorCode"] == "invalid_workspace_id"` (text: `Unknown or
stale workspaceId. Call check_workspace again.`), recheck the original root
once and follow the table. Retry with the new ID on a match. Report a second
ID failure. Permission errors, invalid selectors, registry capacity errors,
empty searches and partial results stay on the current transport.

Use `paths: ["."]` for the whole project and `paths: ["modules"]` for its
`modules` directory. Use `structural_search` for one query and `batch_search`
for several queries over the same files. Inline source, `languages` and
`query_validate` need no workspace check or ID.

Discover the grammar IDs, suffixes and `file_skeleton` and `call_graph` support with `languages`. For a shared `.h` suffix, select `c` or `cpp` from the project's language or the user's request. If the distinction matters and the language is unknown, ask or report both interpretations separately.

| Question | First action | Follow-up |
| --- | --- | --- |
| What API does this file expose? | Use `file_skeleton` with the confirmed ID, one relative `path` and the advertised `language`. | Stop if signatures suffice. For implementation details inspect the selected range or use a focused capture. |

For example, call `file_skeleton` with
`{"language":"python","path":"src/worker.py","workspaceId":"<confirmed ID>"}`.
If the tool is absent, follow the CLI guide above. Keep `qualifiedName` and
`range.startByte` together to distinguish overloads. Report `truncated`,
`incomplete` and `hasSyntaxErrors` when set. The outline can include private
and nested declarations.

For `call_graph`, pass a function's `qualifiedName` and `range.startByte`
as `qualifiedName` and `startByte` with the same path, grammar and ID.
Choose `direction` (`callers` or `callees`). Add `paths` for cross-file
lookup. Only `edges` link resolved calls. Check `ambiguous`, `unresolved`,
`scope`, `incomplete` and `truncated` before reporting an absence.

Use a shallow `syntax_tree` on a representative snippet or file when node names are uncertain. Check unfamiliar queries with `query_validate`. Its diagnostic offset counts UTF-8 bytes. After a query error, inspect the node or correct the query before retrying. Capture the smallest node that answers the question.

Use `path` for one file or `paths` for a filtered scope. For `batch_search`,
give each query an explicit language and a meaningful unique ID. Use
project-relative paths and a small match budget.

Report paths and captures as syntax evidence. Use an explicit capture when the answer needs a location. A match with an empty `captures` array has no source range. Rows and UTF-8 byte columns start at zero. For example, a capture with `startRow: 1` is on editor line 2.

Check each batch item's `error`, `truncated`, `incomplete` and `hasSyntaxErrors`, plus the request diagnostics and deadline. A result limit can omit further hits. An incomplete scan can leave files unexamined. Qualify absence accordingly. Handle query errors, rejected paths and partial results in the current mode. When a path is rejected, report the supplied path and its error, then stop that search. Searching a different path requires a new request.

## Query examples

Add the confirmed `workspaceId` to either example when calling over MCP.

Find qualified `QObject::connect` calls in one C++ file with `structural_search`.

```json
{
  "language": "cpp",
  "path": "src/widget.cpp",
  "query": "((call_expression function: (qualified_identifier scope: (namespace_identifier) @owner name: (identifier) @method)) (#eq? @owner \"QObject\") (#eq? @method \"connect\"))",
  "maxMatches": 5
}
```

Find Python functions and classes across `src` with `batch_search`.

```json
{
  "paths": [
    "src"
  ],
  "queries": [
    {
      "id": "functions",
      "language": "python",
      "query": "(function_definition name: (identifier) @name)"
    },
    {
      "id": "classes",
      "language": "python",
      "query": "(class_definition name: (identifier) @name)"
    }
  ],
  "maxTotalMatches": 10
}
```

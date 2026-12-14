# TreeMCP command-line calls

Use the executable from the TreeMCP server configuration. The shipped
configuration uses `TREEMCP_EXECUTABLE`. If there is no configured executable,
use `treemcp` from PATH if available.

Pass the editor's absolute project root as `--workspace-root`, even if the
server serves a different project or the shell runs in a subdirectory.
Pass each configured `--ignore-dir`, `--add-ignore-dir`, and
`--remove-ignore-dir` option and the `--no-default-ignore` flag if present.
Pass these options before `call` so the CLI process uses the same directory
exclusions as the server.
Copy an explicit `--workers N` (alias `--batch-workers N`), including for
`structural_search` with `paths`. For batches, also copy `--max-batch-queries`
when configured. Matching these settings preserves resource limits. Timing and
partial results at a deadline can vary between runs.
When there is no server configuration, use the built-in settings. If configured
exclusions or limits cannot be determined, report which settings are unavailable.
Use the same tool name, project-relative selectors, filters and limits.
Remove `workspaceId` from the JSON. `check_workspace`, `release_workspace` and
`--workspace-mode multi-project` are MCP-only. Use `call languages` for a
call without arguments.

These examples work even from a project's `modules` directory. Substitute the
absolute editor root and the options from the client configuration before `call`.
Pass complex arguments through stdin with `--args -`. Keep executable and
workspace paths quoted. Use the syntax of the client's shell.
OpenCode can run Bash on Windows.

## Single-file search in Bash or another POSIX shell

```sh
project_root='/home/dev/Проект B'
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call structural_search --args - <<'JSON'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
JSON
```

## Single-file search in PowerShell

```powershell
$projectRoot = 'C:\Projects\Проект B'
$treemcp = $env:TREEMCP_EXECUTABLE
if (-not $treemcp) { $treemcp = 'treemcp' }
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
'@ | & $treemcp --workspace-root "$projectRoot" call structural_search --args -
```

## More calls in a POSIX shell

For the remaining [worked examples](workflows.md), set `project_root` to the
absolute editor root as above in each shell session. In PowerShell substitute
the tool name and JSON in the same here-string template. Run only the calls
needed for the task.

### Check an unfamiliar Python pattern

Inspect a snippet, then validate the query before the single-file search.
Stop on `valid: false` and check the diagnostic's byte offset.

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call syntax_tree --args - <<'JSON'
{"language":"python","source":"def refresh(self): pass","maxDepth":2}
JSON
```

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call query_validate --args - <<'JSON'
{"language":"python","query":"(function_definition name: (identifier) @name)"}
JSON
```

### Find qualified QObject::connect calls

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call structural_search --args - <<'JSON'
{"language":"cpp","path":"src/widget.cpp","query":"((call_expression function: (qualified_identifier scope: (namespace_identifier) @owner name: (identifier) @method)) (#eq? @owner \"QObject\") (#eq? @method \"connect\"))","maxMatches":5}
JSON
```

### Search for Python functions and classes together

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call batch_search --args - <<'JSON'
{
  "paths": ["src"],
  "queries": [
    {"id":"functions","language":"python","query":"(function_definition name: (identifier) @name)"},
    {"id":"classes","language":"python","query":"(class_definition name: (identifier) @name)"}
  ],
  "maxTotalMatches": 10
}
JSON
```

### Outline a class and trace a selected method's callers

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call file_skeleton --args - <<'JSON'
{"language":"cpp","path":"navigation/cache.h"}
JSON
```

Wait for the outline. For an overview, stop once the signatures suffice.
For incoming calls use the selected function's `qualifiedName` and
`range.startByte`. Here `Cache::clear` starts at byte 79. The example's
two-file budget deliberately leaves the scan incomplete.

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call call_graph --args - <<'JSON'
{"language":"cpp","path":"navigation/cache.h","qualifiedName":"Cache::clear","startByte":79,"direction":"callers","depth":1,"paths":["navigation"],"maxFiles":2}
JSON
```

Only `reset` has a resolved edge to `Cache::clear` in these two files.
Report the unresolved `other.clear()` separately and mention the skipped file.

### Trace two hops from main

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call call_graph --args - <<'JSON'
{"language":"cpp","path":"navigation/start.cpp","qualifiedName":"main","direction":"callees","depth":2,"paths":["navigation"]}
JSON
```

## Interpret the result

Exit 0 returns one UTF-8 JSON object on stdout. Inspect capture text and
ranges, and check `truncated`, `incomplete`, `deadlineExceeded`,
`diagnostics` and per-item `error` where present before reporting coverage.
`query_validate` can return `valid: false` with exit 0.

Exit 1 reports a tool or I/O failure on stderr. Exit 2 reports invalid
invocation, JSON or workspace configuration. If the binary is missing,
lacks `call`, or the client cannot execute it, the first launch diagnostic
ends the attempt, even if the shell tool labels the command completed.
Quote that diagnostic and reply immediately that the search could not run.
Keep rejected paths outside subsequent attempts.

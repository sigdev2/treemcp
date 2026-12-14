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

These examples run from a project's `modules` directory. Substitute the
absolute editor root and the options from the client configuration before `call`.
Pass complex arguments through stdin with `--args -`. Keep executable and
workspace paths quoted. Use the syntax of the client's shell.
OpenCode can run Bash on Windows.

## Single-file search in Bash or another POSIX shell

```sh
project_root='/home/dev/Проект B'
cd "$project_root/modules"
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call structural_search --args - <<'JSON'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
JSON
```

## Single-file search in PowerShell

```powershell
$projectRoot = 'C:\Projects\Проект B'
Set-Location -LiteralPath (Join-Path $projectRoot 'modules')
$treemcp = $env:TREEMCP_EXECUTABLE
if (-not $treemcp) { $treemcp = 'treemcp' }
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
'@ | & $treemcp --workspace-root "$projectRoot" call structural_search --args -
```

## File outline in a POSIX shell

```sh
project_root='/home/dev/Проект B'
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call file_skeleton --args - <<'JSON'
{"language":"python","path":"src/worker.py"}
JSON
```

## Incoming calls in a POSIX shell

For a unique definition, use the same path and qualified name. For
overloads add `startByte` from the selected skeleton entry's range.

```sh
project_root='/home/dev/?????? B'
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call call_graph --args - <<'JSON'
{"language":"python","path":"src/worker.py","qualifiedName":"Worker.refresh","direction":"callers","paths":["src"]}
JSON
```

## Batch search in a POSIX shell

```sh
project_root='/home/dev/Проект B'
cd "$project_root/modules"
treemcp="${TREEMCP_EXECUTABLE:-treemcp}"
"$treemcp" --workspace-root "$project_root" call batch_search --args - <<'JSON'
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

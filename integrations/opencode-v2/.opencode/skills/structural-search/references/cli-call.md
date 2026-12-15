# TreeMCP CLI fallback

In Bash, when the executable and editor root are known, **start the command
with both literal paths** as below. No assignments, variables or cd. Use
forward slashes on Windows. Keep the editor root fixed even from subdirectories.
Substitute the tool and JSON from the selected plan.

```text
"<absolute executable>" --workspace-root "<absolute editor root>" call <tool> --args - <<'JSON'
<one JSON object from the matching skill recipe>
JSON
```

One call per shell command. Omit treemcp_, workspaceId and workspace
management calls. For languages use `call languages` without arguments.
Insert configured --ignore-dir, --add-ignore-dir, --remove-ignore-dir,
--no-default-ignore, --workers (alias --batch-workers) and for batches
--max-batch-queries **after the root and before `call`**. Report unavailable settings. Without a
configured path use TREEMCP_EXECUTABLE or treemcp on PATH.

## Single-file search using the environment

Use this variant only if the configured executable path is unknown.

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

See [more CLI examples](workflows.md#more-calls-in-a-posix-shell).

## Apply the selected plan

- One pattern → structural_search. Capture only names for inventories.
  Python functions include methods. A name alone cannot tell them apart.
- Several patterns → batch_search. Put paths at the top level, language
  **inside each query only**. For example
  `{"paths":["lib"],"queries":[{"id":"classes","language":"python","query":"(class_definition name: (identifier) @name)"},{"id":"functions","language":"python","query":"(function_definition name: (identifier) @name)"}]}`
- File API → file_skeleton once. Return the signatures and start rows
  directly, even for a single declaration. Skip verification searches.
- Known function and file → call_graph **without a preliminary outline**.
  For direct callees use
  `{"language":"cpp","path":"app/main.cpp","paths":["app"],"qualifiedName":"main","direction":"callees","depth":1}`.
  For two hops change depth to 2. For incoming calls use callers.
  A one-file budget requires `"maxFiles":1` in the graph request.
- Only when choosing the root by signature, run file_skeleton first.
  Transfer qualifiedName and range.startByte to the graph JSON together,
  e.g. `"qualifiedName":"Widget::show","startByte":86`. Read the actual
  offset from the selected function.

Exit 0 returns one UTF-8 JSON object. Check coverage, diagnostics and
per-item errors. query_validate can return valid=false. Exit 1 means tool
or I/O failure and 2 means invalid invocation, JSON or workspace configuration.
On launch failure, denial or nonzero exit, quote the first diagnostic,
say the search could not run and stop, even if shell reports completion.

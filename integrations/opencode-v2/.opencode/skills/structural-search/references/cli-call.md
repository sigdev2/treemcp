# TreeMCP CLI

Run TreeMCP directly in the selected project, including when a server
is connected to another project. Keep the configured directory exclusions,
worker, batch and source size limits before the command. Preserve an
operator-supplied `--max-file-size` without raising it on errors. Use one shell invocation per
search. Never pass projectRoot or workspaceId in CLI JSON.
Keep `--workspace-root` before every `search` and `call`, including
`call query_validate` and inline snippets. A client can restrict shell
permission to this command prefix even when no file is opened.

With `--file` omit `--language` for known unique file extensions. Set it
on unknown suffixes and ambiguous headers. For `definitions`, `references`
and `metrics` with only `--scope`, always set `--language` even if every
path has the same extension. For example,
`search definitions --language csharp --scope src --kind function --name Run`
includes methods. Both `.kt` and `.kts` use `kotlin`. When unsure, run
`call languages` for IDs, extensions, operations and kinds. For Ruby brace
blocks use `call structural_search` with `ruby` and `(block) @body`.

For JSON use `call symbol_search --args -` and the same fields as in the
skill. Custom patterns use the tools below. On Windows use forward slashes
in Bash and the configured absolute executable path when available.

## Single-file search using the environment

Use this variant if the executable is on PATH or in TREEMCP_EXECUTABLE.
Use the following commands when TREEMCP_PROJECT_ROOT contains the selected
absolute editor root. A running server might have a different root.
Prefer an argument array when available. In Bash keep variables quoted and
send arbitrary values as serialized JSON through a quoted here-document.
Never paste paths or query text into shell source.

```sh
project_root="${TREEMCP_PROJECT_ROOT:?Select the editor root}"
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call structural_search --args - <<'JSON'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
JSON
```

## Single-file search in PowerShell

```powershell
$projectRoot = $env:TREEMCP_PROJECT_ROOT
if (-not $projectRoot) { throw 'Select the editor root' }
$treemcp = $env:TREEMCP_EXECUTABLE
if (-not $treemcp) { $treemcp = 'treemcp' }
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
@'
{"language":"python","path":"src/worker.py","query":"(function_definition name: (identifier) @name)","maxMatches":5}
'@ | & $treemcp --workspace-root "$projectRoot" call structural_search --args -
```

## Review code and check a query

```sh
treemcp --workspace-root "$project_root" search metrics --file src/worker.py --details
treemcp --workspace-root "$project_root" search metrics --scope src --language python --max-files 25 --totals-only
treemcp --workspace-root "$project_root" call query_validate --args '{"language":"python","query":"(_) @node","explain":true}'
```

Compare function complexity, nesting and line spans in the first result.
Use the second result's scanned files and status to qualify totals. The last
command reports a broad wildcard without executing it. Omit `explain` for
just validity, pattern count or an error offset.

## Planned searches

```sh
treemcp --workspace-root "$project_root" search definitions --language python --scope src
treemcp --workspace-root "$project_root" search definitions --language python --scope src --kind method --name refresh --details
treemcp --workspace-root "$project_root" search node_at --file src/worker.py --row 1 --column 8 --max-text-bytes 32
treemcp --workspace-root "$project_root" search outline --file src/worker.py
treemcp --workspace-root "$project_root" search outline --item src/worker.py --item src/task.py --explicit-ranges
treemcp --workspace-root "$project_root" search source --file src/worker.py --target Worker.refresh --kind method
treemcp --workspace-root "$project_root" search source --item '{"id":"1","file":"src/worker.py","target":"Worker.refresh"}' --item '{"id":"2","file":"src/task.py","target":"dispatch"}'
treemcp --workspace-root "$project_root" search callers --language cpp --file navigation/cache.h --scope navigation --target Cache::clear
treemcp --workspace-root "$project_root" search callees --file navigation/start.cpp --scope navigation --target main --depth 2
treemcp --workspace-root "$project_root" search tests --file checks/api.py --scope checks --target refresh --depth 2
treemcp --workspace-root "$project_root" search callers --impact --scope navigation --depth 2 --change '{"file":"navigation/cache.h","target":"Cache::clear"}'
```

Use the second result's path and byte position for the third command if
the question requires syntax context. Alternatively pass `--start-byte`
from the hit in place of both `--row` and `--column`. For unsupported kinds
check `treemcp call languages`. A partial scan may have missed definitions.

For related tests keep helper modules in scope. Report the test and each
call site in its `edgePath`. For impact, repeat `--change` for other
declarations or current UTF-8 byte ranges. A partial result may omit
affected files. Leave version control and execution to the client.

The grouped outline returns IDs `"1"` and `"2"` in `evidence.results`.
With `--explicit-ranges` select a call target by `declarationRange.startByte`
and a syntax node by `nameRange.startByte`. For custom IDs or shared headers
pass an `items` array to `call symbol_search --args -`.

Read a known implementation directly with `source`. Quote the returned
`text` and cite `declarationRange.startRow`. Each `--item` for source takes
one complete JSON selector. Group only independent selections. If the
next target depends on the first body, wait for that result. Use
`--max-text-bytes` for a smaller prefix and report any clipping.

Keep the project-relative directory as `--scope` from any working directory.
Use `--max-files` to limit scanning and `--max-matches` to limit matches
per definition kind. Report partial coverage and clipping independently.
Only claim absence for an empty result or kind with `absenceSupported: true`
within the requested scope and supported syntax.
[Compare both limits](workflows.md#distinguish-a-partial-scan-from-clipped-output).

## Combine compatible searches

Repeat `--scope` to select specific files without scanning their siblings.
Repeat `--kind` for several built-in declaration kinds with the same filters.
Use `--item` only for outlines (plain paths) and source (JSON selectors).
Use `--change` for combined change impact within a grammar.

```sh
treemcp --workspace-root "$project_root" search metrics --language python --scope src/worker.py --scope src/task.py --totals-only
treemcp --workspace-root "$project_root" search definitions --scope src --language python --kind class --kind import
```

For a single custom pattern over multiple files use `structural_search`
with a `paths` array. For [several supplied patterns](workflows.md#run-both-supplied-python-queries)
put the paths once at the top of `batch_search` and the grammar inside
each entry in `queries`. Give each query a unique string ID.
For different operations use one command per operation.

## Maps and filters

Use one map for orientation. For a module relationship start directly
with the starting file and scope. Follow `edgePath` through `imports`
for a destination. Use `--direction reverse` to find importers. State
which files were scanned if partial and leave absence undecided.

```sh
treemcp --workspace-root "$project_root" search repository_map --scope navigation
treemcp --workspace-root "$project_root" search dependencies --file navigation/jobs.cpp --scope navigation --destination navigation/cache.h
```

For imported names or include paths use `search definitions --file navigation/jobs.cpp --kind import`.
Keep the spelling returned by the grammar, including any quotes. See the
[paired import example](workflows.md#which-headers-does-a-file-include).

For methods under a known owner, add `--owner Worker --prefix ref` or
use `--qualified-name Worker.refresh` alone. Use `--missing-docs` to filter
and `--documentation --max-doc-bytes 128` for summaries. For every syntax
occurrence run `search references --file src/worker.py --name refresh`.
Use `callers` for verified incoming edges. For per-function scores use
`search metrics --file src/worker.py --min-complexity 1 --breakdown`.
The thresholds `--min-lines` and `--min-nesting` also include ties.

See [more CLI examples](workflows.md#more-calls-in-a-posix-shell).

Exit 0 returns one UTF-8 JSON object. Check status, coverage, diagnostics and
per-item errors. query_validate can return valid=false. Exit 1 means tool
or I/O failure and 2 means invalid invocation, JSON or workspace configuration.
On launch failure, denial or nonzero exit, quote the first diagnostic,
say the search could not run and stop, even if shell reports completion.

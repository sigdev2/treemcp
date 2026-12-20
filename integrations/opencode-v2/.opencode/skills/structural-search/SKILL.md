---
name: structural-search
version: "1.1.0"
description: Use TreeMCP over MCP or CLI for repository maps, dependencies, declarations, references, documentation, signatures, implementations, call paths, related tests, change impact, metrics and Tree-sitter queries. Group independent lookups across files and patterns.
---

# TreeMCP source lookup

**Choose the interface from the current tools and the user's request.** When `treemcp_symbol_search` is listed, use it directly for every built-in search, including batches. A configured executable path and shell name only describe the environment. Use the shell only for an explicit CLI request, unavailable MCP or a confirmed project mismatch.

**CLI only?** Check for a shell execution tool (`shell` in OpenCode) in the current tool list first. If absent or denied, report that the CLI is unavailable and stop. No reads or MCP fallback.

If several editor projects fit and none is selected, ask which one and wait without calling tools. Otherwise use the absolute editor root as `<root>`.

**A bare filename is already a complete project-relative path.** Even from a nested shell, `api.py` means `file: "api.py"` or `--file api.py`. Copy each path exactly once per selection. Never prepend the current directory, try alternative paths or locate a supplied file with `find`. Use `review` when the user names that directory. For “files under review” use the specified files or scope. If the scope is unclear, ask.

**A named area selects a directory.** For “I'm new to app” use one `repository_map` with `scope: "app"` or `--scope app`. The map already gives language counts, inferred entry points and import rankings. Stop after the map. Reserve `.` for an explicit whole-project request.

This skill is already loaded. TreeMCP checks the paths during the search. Go directly to that search. Skip skill reloads, directory listings, path checks, help, previews and verification calls.

- **Default MCP** — call `symbol_search` (often `treemcp_symbol_search`) directly with `projectRoot` on every built-in operation. It verifies the root itself. Custom Tree-sitter tools have separate rules below.
- **CLI requested or MCP unavailable** — start each shell command with the configured executable and `--workspace-root`. Keep configured exclusions, worker, batch and source size limits before `search` or `call`. Use one command per request. Omit projectRoot and workspaceId from CLI JSON.
- Only on `projectMismatch` or a workspace check returning `matches: false`, retry once via CLI for the original project if allowed. Never change server roots. On denial, launch failure, nonzero exit or invalid request, report the first diagnostic and stop. Check individual results on a partial success.

## Choose the operation by the evidence needed

| Question | Built-in operation | Selection |
| --- | --- | --- |
| Languages and file counts in a codebase, entry points, most imported modules | `repository_map` | scope |
| Files linked by imports or re-exports | `dependencies` | file and scope, reverse for importers |
| Names, owners, declarations matching filters, literal import spellings | `definitions` | file or scope, kinds |
| All occurrences of an identifier including non-call uses | `references` | file or scope, exact name |
| File API, signatures, lexical parents, prototypes | `outline` | file or items |
| Exact implementation including header and body | `source` | file and target, or items |
| Confirmed calls into / out of a function | `callers` / `callees` | definition file, target and scope |
| Tests reaching a function, including via helpers | `tests` | definition file, target and scope |
| Affected functions, files and distances | `callers` with impact | scope plus a root or changes |
| Line counts, size, complexity, nesting | `metrics` | file or language and scope |
| Node at a known byte position | `node_at` | file, position and maxTextBytes for text |

Use a unique file extension to infer the grammar. For a scope without a defining file, supply `language` except for mixed `repository_map` and `dependencies`. Set language on unknown extensions and shared headers (.h needs c or cpp unless the target uses ::). Use ruby (.rb), kotlin (.kt and .kts), swift (.swift), php (.php), haskell (.hs), zig (.zig) and csharp (.cs). For supported grammars, extensions or kinds use `languages` with no arguments, or `call languages` on CLI.

## Group independent work before calling

Choose the smallest set of requests that covers the question. Keep the user's order and explicit requests for separate searches. Combine compatible filters only when the requested evidence and limits are the same.

- Group known signatures in one **outline**, known implementations in one **source**, even in the same file. These are the only operations with `items`.
- For the same filters over several files or directories use one `scope` array (repeat `--scope`, up to 64 paths). Keep just those paths. One grammar per definitions, references or metrics search. Group definition kinds on that search.
- For combined change impact group same-language roots in `changes`.
- Count the **patterns** for custom Tree-sitter searches. One pattern over many files takes one `structural_search` with `paths`. Several patterns over the same files take one `batch_search` with `paths` and `queries`.
- **Different evidence** needs one targeted request per operation. For example, `references` and `callers` may run together. Each MCP session runs only one graph request at a time. Wait for `repository_map`, `dependencies`, `callers` (including impact), `callees` or `tests` to finish before starting another graph request. This limit excludes `dryRun`. Never put operations in a Tree-sitter batch.
- **Dependent selection** needs separate turns. To quote an implementation and the helper it calls, use `source` twice. Wait for the first body before selecting the next target. If asked only for a call chain, use one graph request with the requested depth.

### Signatures and implementations

One known file API needs one `outline`. Several files take up to 16 items with unique nonblank string IDs. Each item carries its own file and any needed language. Omit top-level file, language and selectors. CLI outline takes a plain path per `--item` and assigns IDs from "1". For ambiguous extensions or custom IDs use `call symbol_search` with JSON.

`{"projectRoot":"<root>","operation":"outline","items":[{"id":"1","file":"src/worker.py"},{"id":"2","file":"src/task.py"}]}`
`"<exe>" --workspace-root "<root>" search outline --item src/worker.py --item src/task.py`

Report signatures and rows only. A complete outline covers the file even with one entry. Python public module functions have `parent: null` and no leading underscore. Inspect exports separately only for explicit export questions. If asked to read the whole file, use one read at the absolute editor root joined to the supplied path. Subtract one from one-based reader line numbers.

**Known file and target** — the first call for implementation code is always `source` with those two values. Skip `definitions`, outline, path discovery and file reads. This also applies to a local helper identified in a previous result. Keep the same file and change only the target. For overloads supply a signature or declaration startByte. Use singular `kind` to narrow a selection.

`{"projectRoot":"<root>","operation":"source","file":"lib/api.py","target":"save"}`
`"<exe>" --workspace-root "<root>" search source --file lib/api.py --target save`

**Several known targets** take one ordered `source` with one item per target. Copy the supplied path into each item even if the file is the same. On CLI the first and only command starts with the executable, followed by `--workspace-root` and the configured limits. Repeat `--item` with **one JSON object** per source selection. The 16-item limit for outline and source is independent of `--max-batch-queries`.

`{"projectRoot":"<root>","operation":"source","items":[{"id":"1","file":"api.py","target":"save"},{"id":"2","file":"api.py","target":"load"}]}`
`"<exe>" --workspace-root "<root>" search source --item '{"id":"1","file":"api.py","target":"save"}' --item '{"id":"2","file":"api.py","target":"load"}'`

For both operations match `evidence.results` by ID. Keep successful entries even when another fails. A `stale` selector means a missing declaration or outdated selection. Report it for that item and stop without a reference search. Report skipped or failed selections individually. Ask for a choice on ambiguity. For exact code quote `source.text` from each result (single selection uses `evidence.source`) with path and `declarationRange.startRow`. The slice starts at the declaration token, so preserve the indentation returned on subsequent lines. Label clipped text as a prefix.

### Definitions, documentation and occurrences

For one named file use `file` and omit scope. **Several groups of names take one search** with `kinds` as a list. On CLI repeat `--kind` within that same command. The result already groups matches by kind in `evidence.items`. Split only for incompatible filters or an explicit limit on the number of kinds.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":["function","import"]}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --kind import`

`function` includes methods, so adding `method` duplicates them. For methods only use `method` where supported. Other kinds include class, type and variable. For imported names or literal include paths select `import`. Report names and rows only. Python returns the local alias when present. The result has no separate alias flag, so never infer whether an alias was used. Preserve quotes on literal paths. Names alone cannot establish ownership. An owner filter cannot select imports.

Use `owner` with `prefix` or exact `name`, or `qualifiedName` alone (`--qualified-name`). Qualification uses :: for C, C++ and Rust, dots elsewhere. Add `details` for signatures and qualified names. Use `missingDocs` to filter undocumented declarations or `documentation` for summaries, also available on outline.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"method","owner":"Cache","prefix":"load"}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind method --owner Cache --prefix load`
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"function","missingDocs":true}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --missing-docs`

For every use of a spelling including definitions, report each syntax role and row. A call role alone cannot establish its resolved target.
`{"projectRoot":"<root>","operation":"references","file":"lib/api.py","name":"save"}`
`"<exe>" --workspace-root "<root>" search references --file lib/api.py --name save`

### Python classes and functions together

Replace `src` with the requested scope. Assume default limits unless specified.

**Single-kind limit.** If `kinds` says “Specify one kind explicitly”, has `maxItems: 1`, or `--max-batch-queries 1` applies, search for classes first. Only after success request functions with the same root, scope and filters.

- MCP — use `symbol_search` with `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"class"}`. After success change only `kinds` to `"function"`.
- CLI — each process needs the limit flag. Run these commands in separate tool calls.
  1. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind class`
  2. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind function`

**Default for classes and functions together** — get both groups in **one search**. Omit `--kind` and `kinds` for this pair only.

- MCP — `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src"}`
- CLI — `"<exe>" --workspace-root "<root>" search definitions --language python --scope src`

Report both groups separately from `evidence.items` with paths and zero-based rows. Functions include methods.

## Pass CLI arguments safely

Prefer an argument array. Start with the configured executable. Skip `cd`, assignments and shell setup. Each placeholder, path, scope and signature is one argument. Examples use Bash quoting. Quote each entire argument independently (e.g. `shlex.quote`). Never interpolate untrusted text, even inside double quotes. Use quoted environment variables only if the client supplies them. For Windows PowerShell pipe UTF-8 JSON to `call TOOL --args -` as in the [PowerShell example](references/cli-call.md#single-file-search-in-powershell).

For arbitrary paths, names, signatures or queries pass single-line JSON to `call` on stdin with a quoted delimiter. Omit `projectRoot` in CLI JSON.

```sh
"$TREEMCP_EXECUTABLE" --workspace-root "$TREEMCP_PROJECT_ROOT" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"team's $sources","kinds":"function"}
JSON
```

## Metrics and syntax at a position

Use `metrics` on the exact file for line counts or complexity. For per-function values use `details`. To explain scores add `breakdown` in the same call. Sum base and decision counts. Apply inclusive minimums with minComplexity, minLines and minNesting. Filters limit the function list, totals still cover all scanned code.

`{"projectRoot":"<root>","operation":"metrics","file":"lib/api.py","minComplexity":4,"breakdown":true}`
`"<exe>" --workspace-root "<root>" search metrics --file lib/api.py --min-complexity 4 --breakdown`

For combined counts use one `metrics` with **language, scope and totalsOnly together on the first call**. Language is required even when every path in the scope ends in the same extension. Include any requested `maxFiles` budget. Keep the named directory even for a one-file limit. For several specific paths, repeat `--scope` in the same command.

`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":["lib/a.py","lib/b.py"],"totalsOnly":true}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib/a.py --scope lib/b.py --totals-only`
`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":"lib","totalsOnly":true,"maxFiles":2}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib --totals-only --max-files 2`

For totals read `evidence.totals` directly. The tool has already combined all files. Report `totalLines` as the physical total, with `codeLines`, `commentLines` and `blankLines` as parts of it. Report `scanned.files` if partial and leave the full count unknown. For per-file comparisons omit totalsOnly. Counts alone cannot supply declaration rows.

For a known location use `node_at` with zero-based UTF-8 byte coordinates. Text is disabled by default. If asked for the text include `maxTextBytes` (`--max-text-bytes`) on the first call. Read `evidence.node` and `ancestors[0]` for the nearest named parent.
`{"projectRoot":"<root>","operation":"node_at","file":"lib/api.py","row":3,"column":4,"maxTextBytes":128}`
`"<exe>" --workspace-root "<root>" search node_at --file lib/api.py --row 3 --column 4 --max-text-bytes 128`

For follow-ups that need coordinates from definitions or outline, request `explicitRanges: true` or `--explicit-ranges`. Use `nameRange.startByte` in place of row and column for syntax, `declarationRange.startByte` to select a call target.

## Calls, related tests and change impact

Always supply `scope` for these operations. For calls **within a file**, repeat the exact path as both file and scope. Across files supply the defining file and the requested search area. The defining file counts toward maxFiles.

`{"projectRoot":"<root>","operation":"callers","file":"lib/store.rb","scope":"lib/store.rb","target":"save"}`
`"<exe>" --workspace-root "<root>" search callers --file lib/store.rb --scope lib/store.rb --target save`

For known callers or callees start from the supplied target. Use a qualified method name when given. For a supplied overload pass its local name and signature directly. If a local C++ name in a shared header is ambiguous, present candidates and rows and ask which one. Skip header reads.

`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"app/types.h","scope":"app","target":"save","signature":"void save()"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file app/types.h --scope app --target save --signature "void save()"`

Direct callers and callees default to depth 1. Trace multiple hops with one request. For tests keep production files and helpers in scope. Use depth 1 for direct tests only, otherwise the requested depth (default 3).

`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main","depth":2}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main --depth 2`
`{"projectRoot":"<root>","operation":"tests","file":"lib/api.py","scope":".","target":"refresh","depth":2}`
`"<exe>" --workspace-root "<root>" search tests --file lib/api.py --scope . --target refresh --depth 2`

For one change use `callers` with file, target, scope and `impact: true` (`--impact`). For multiple changes replace file and target with up to 16 same-language `changes`. Repeat `--change` with one JSON object per change. For a current byte range use startByte and exclusive endByte instead of target. Mark deletions with `deleted: true`.

`{"projectRoot":"<root>","operation":"callers","impact":true,"scope":"lib","depth":2,"changes":[{"file":"lib/api.py","target":"save"},{"file":"lib/ui.py","target":"show"}]}`
`"<exe>" --workspace-root "<root>" search callers --impact --scope lib --depth 2 --change '{"file":"lib/api.py","target":"save"}' --change '{"file":"lib/ui.py","target":"show"}'`

Check every `evidence.changes` entry in order. Report unmapped changes and affectedFiles. For each row of `evidence.impact`, copy the function name from `nodes[row.node].qualifiedName`, the file from `nodes[row.node].path` and the distance from `row.hops`. Include every changed root at 0 hops, even a root with no callers.

For tests and impact follow each `edgePath` through `edges`. Each edge runs from `nodes[edge.caller]` to `nodes[edge.callee]`. Cite the caller's path and edge row. **An alias is only the spelling at the call site.** If `sync` calls `save` through the alias `write`, the graph has one edge, `sync` → `save`. Never substitute `edge.spelling` for a node or insert it as another hop. Separate unresolved dispatch and hints from confirmed paths. Static paths cannot prove runtime coverage or safety.

## Repository and module questions

For project orientation go straight to `repository_map`. It checks the directory itself. Skip `ls`, `pwd` and reads. **A bare directory name is the scope.** An introduction to `app`, an overview of `app` and languages under `app` all require `scope: "app"` or `--scope app`. Never replace a named directory with `.`. Omit language for mixed code.

`{"projectRoot":"<root>","operation":"repository_map","scope":"app"}`
`"<exe>" --workspace-root "<root>" search repository_map --scope app`

Omit maxFiles unless given a budget. Even with a one-file budget keep the named directory.
`{"projectRoot":"<root>","operation":"repository_map","scope":"app","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search repository_map --scope app --max-files 1`

Use `evidence.inventory` for counts, inferred entry points and frequently referenced modules. Cite examples by source and row with the exact spelling. For partial scans name scanned files and acknowledge possible missing languages.

For module relationships use `dependencies` directly. Always include `scope` (`--scope`), even with both endpoints. Default direction is forward, depth 1. Use reverse for importers. For two endpoints set file, destination and the requested depth. Trace `edgePath` through `evidence.imports` and cite the source and row of each step. One shortest path need not be unique.

`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/lib.ts","direction":"reverse"}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/lib.ts --direction reverse`
`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/start.ts","destination":"app/lib.ts","depth":2}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/start.ts --destination app/lib.ts --depth 2`

## Custom Tree-sitter queries

These are separate tools. On CLI keep `--workspace-root` before `call` even for query validation or inline source. Use JSON for `--args`. On MCP inline source, languages and query_validate take no workspace ID.

For MCP **file** searches with syntax_tree, structural_search or batch_search, call `check_workspace` once with the absolute projectRoot. Wait for matches=true and pass that workspaceId at the top level of the search. Finish after the search and keep the ID for reuse while the editor project is open. Only call `release_workspace` when the project itself closes.

- **Validity, explanation or risk only** — call `query_validate` on the exact query without executing it. Include explain only for explanation, captures or risks. Report diagnostic and byteOffset for invalid syntax. Warnings are heuristic. `(_)` selects named nodes, bare `_` also matches anonymous tokens.
- **Tree shape or node types** — use `syntax_tree` with language and either inline source or a file path. Set maxDepth as requested. When writing an unfamiliar pattern inspect a shallow tree and validate first.
- **One supplied pattern** — execute directly using `structural_search` with language, query and one of source (snippet), path (one file) or paths (directory or multiple files). Several files still take one request.
- **Several independent patterns on the same paths** — call `batch_search` once. Place `paths` at the top level and each pattern once in `queries` with its own unique string id, language and query. Every query runs over the shared paths. Omit items and top-level language. Keep priority order, respect the configured query limit (default 16) and shared match budget.

`{"language":"python","query":"(identifier) @name","explain":true}`
`"<exe>" --workspace-root "<root>" call query_validate --args '{"language":"python","query":"(identifier) @name","explain":true}'`
`"<exe>" --workspace-root "<root>" call syntax_tree --args '{"language":"python","source":"x + y","maxDepth":3}'`
`"<exe>" --workspace-root "<root>" call structural_search --args '{"language":"python","paths":["src/task.py","src/worker.py"],"query":"(parameters) @params"}'`

MCP batch example after a successful workspace check
`{"workspaceId":"<id>","paths":["src/task.py","src/worker.py"],"queries":[{"id":"p","language":"python","query":"(parameters) @params"},{"id":"s","language":"python","query":"(pass_statement) @stmt"}]}`

CLI equivalent
`"<exe>" --workspace-root "<root>" call batch_search --args '{"paths":["src/task.py","src/worker.py"],"queries":[{"id":"p","language":"python","query":"(parameters) @params"},{"id":"s","language":"python","query":"(pass_statement) @stmt"}]}'`

Read `items` by ID, checking error, incomplete and truncated separately. For an item with `error`, quote its message and byteOffset in place of a match count. `Unknown node type` means compilation failed before matching. Keep good matches from the other items. Never rewrite a supplied pattern or rerun successful items. See [worked examples](references/workflows.md) and [CLI syntax](references/cli-call.md) for further details.

## Finish from evidence

Apply budgets on the first request. Use `maxFiles` (`--max-files`) for scanned files, `maxMatches` (`--max-matches`) per definition kind or for references, and `maxEntries` (`--max-entries`) for an outline. Keep the requested scope and stop at the budget.

Cite project-relative paths and zero-based `range.startRow`. Report partial coverage, clipping and skipped work separately. Claim absence only for an empty result or kind with `absenceSupported: true`, within the searched scope, filters and supported syntax. When `next` is `cite`, finish that lookup without verification calls.

After the last tool result send a final answer in the user's language. Include every requested item, even if the tool already displayed it.

- **Source** — give each requested header and body in its own code block with the file and declaration row.
- **Line totals** — use “N physical lines, of which M are code” and stop. For example, 12 physical lines with 9 code lines still total 12.
- **Impact** — list each node's qualified name, path and hops, including roots at zero. Get names from nodes even for aliased calls.
- **Batch error** — distinguish a pattern that failed to compile from a successful search that matched nothing.

**Before sending a request**, keep the file or directory exactly as supplied in every MCP argument and every CLI command. Even from a subdirectory, `api.py` stays `api.py` in every item and every follow-up.

**CLI only with no shell** means zero tool calls. Report the unavailable CLI in the user's language and stop. When both interfaces are available, default to direct MCP unless the user requested CLI.

---
name: structural-search
version: "2.0.0"
description: TreeMCP via MCP or CLI for code maps, imports, definitions, docs, signatures, implementations, references, calls, tests, impact, metrics and Tree-sitter queries. Batch independent lookups.
---

# TreeMCP source lookup

**Choose the interface from the current tools and the user's request.** When `treemcp_symbol_search` is listed, use it directly for every built-in search, including batches. A configured executable path and shell name only describe the environment. Use the shell only for an explicit CLI request, unavailable MCP or a confirmed project mismatch.

**CLI only?** Check for a shell execution tool (`shell` in OpenCode) in the current tool list first. If absent or denied, report that the CLI is unavailable and stop. No reads or MCP fallback.

**Several editor projects and none selected?** Ask “Which project should I search?” and stop. Zero calls, even to the shell. Otherwise use the absolute editor root as `<root>`.

**A bare filename is already a complete project-relative path.** Even from a nested shell, `api.py` means `file: "api.py"` or `--file api.py`. Copy each path exactly once per selection. Never prepend the current directory, try alternative paths or locate a supplied file with `find`. Use `review` when the user names that directory. For “files under review” use the specified files or scope. If the scope is unclear, ask.

**A named area selects a directory.** For “I'm new to app” use one `repository_map` with `scope: "app"` or `--scope app`. The map already gives language counts, inferred entry points and import rankings. Stop after the map. Reserve `.` for an explicit whole-project request.

This skill is already loaded. TreeMCP checks the paths during the search. Go directly to that search. Skip skill reloads, directory listings, path checks, help, previews and verification calls.

- **Default MCP** — call `symbol_search` (often `treemcp_symbol_search`) directly with `projectRoot` on every built-in operation. It verifies the root itself. Custom Tree-sitter tools have separate rules below.
- **CLI requested or MCP unavailable** — start each shell command with the configured executable and `--workspace-root`. Keep configured exclusions, worker, batch and source size limits before `search` or `call`. Use one command per request. Omit projectRoot and workspaceId from CLI JSON.
- Only on `projectMismatch` or a workspace check returning `matches: false`, retry once via CLI for the original project if allowed. Never change server roots. On denial, launch failure, nonzero exit or invalid request, report the first diagnostic and stop. Check individual results on a partial success.

## Choose the operation

| Question | Built-in operation | Selection |
| --- | --- | --- |
| Languages and file counts in a codebase, entry points, most imported modules | `repository_map` | scope |
| Files linked by imports or re-exports | `dependencies` | file and scope, reverse for importers |
| Names, owners, declarations matching filters, literal import spellings | `definitions` | file or scope, kinds |
| All occurrences of an identifier including non-call uses | `references` | file or scope, exact name |
| File API, signatures, lexical parents, prototypes | `outline` | file or items |
| Exact implementation including header and body | `source` | file and target, or items |
| Confirmed calls into / out of a function | `callers` / `callees` | definition file, target and scope |
| Which tests call a function directly or via helpers | `tests` | definition file, target and scope |
| Affected functions, files and distances | `callers` with impact | scope plus a root or changes |
| Line counts, size, complexity, nesting | `metrics` | file or language and scope |
| Node at a known byte position | `node_at` | file, position and maxTextBytes for text |

Infer from unique extensions. Specify language for unknown suffixes, shared .h (c or cpp) and scopes without a file except mixed maps and dependencies. Discover grammars and kinds with `languages` or `call languages`.

## Group independent work before calling

Group compatible filters and limits. Respect user order and requests for separate searches.

- Group known signatures in one **outline**, known implementations in one **source**, even in the same file. These are the only operations with `items`.
- For the same filters over several files or directories use one `scope` array (repeat `--scope`, up to 64 paths). Keep just those paths. One grammar per definitions, references or metrics search. Group definition kinds on that search.
- For combined change impact group same-language roots in `changes`.
- Count the **patterns** for custom Tree-sitter searches. One pattern over many files takes one `structural_search` with `paths`. Several patterns over the same files take one `batch_search` with `paths` and `queries`.
- Different evidence ⇒ one request per operation. `references` and `callers` may run together. Serialize graph searches (map, dependencies, calls, tests and impact) per MCP session. Never put operations in a Tree-sitter batch.
- **Dependent selection** needs separate turns. To quote an implementation and the helper it calls, use `source` twice. Wait for the first body before selecting the next target. If asked only for a call chain, use one graph request with the requested depth.

### Signatures and implementations

Compare signatures across languages with one `outline`. Group up to 16 items with unique nonblank string IDs. Each item has its own file and optional language. Omit top-level file, language and selectors. CLI outline takes plain paths per --item.

`{"projectRoot":"<root>","operation":"outline","items":[{"id":"1","file":"src/worker.py"},{"id":"2","file":"src/task.py"}]}`
`"<exe>" --workspace-root "<root>" search outline --item src/worker.py --item src/task.py`

One complete outline suffices. Report signatures and rows. Python public module functions have parent null and no leading underscore. Only for an explicit whole-file read, read root/path once and convert one-based reader output to zero-based rows.

**Known file and target** — the first call for implementation code is always `source` with those two values. Skip `definitions`, outline, path discovery and file reads. This also applies to a local helper identified in a previous result. Keep the same file and change only the target. For one target use file and target directly. For overloads supply a signature or declaration startByte. Use singular `kind` to narrow a selection.

`{"projectRoot":"<root>","operation":"source","file":"lib/api.py","target":"save"}`
`"<exe>" --workspace-root "<root>" search source --file lib/api.py --target save`

**Several known targets** ⇒ one `source` with up to 16 ordered items. Repeat the supplied path per target even in the same file. CLI repeats --item with one JSON object per source selector.

`{"projectRoot":"<root>","operation":"source","items":[{"id":"1","file":"api.py","target":"save"},{"id":"2","file":"api.py","target":"load"}]}`
`"<exe>" --workspace-root "<root>" search source --item '{"id":"1","file":"api.py","target":"save"}' --item '{"id":"2","file":"api.py","target":"load"}'`

Match evidence.results by ID. Keep successes, report skipped, failed and stale items separately without retries. Ask for a choice on ambiguity. Quote each source.text verbatim with declarationRange.startRow. Label clipped prefixes.

### Definitions, documentation and occurrences

One file ⇒ `file` without scope. Multiple kinds ⇒ one definitions with a `kinds` list (repeat `--kind`). Read the groups in evidence.items.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":["function","import"]}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --kind import`

`function` includes methods. Use `method` for methods alone. Preserve quotes in import paths.
For a complete Python import inventory, return a two-column table of **local spelling** and **row**, then stop. A spelling can already be a local alias. The result cannot tell you whether it is one. Omit original import statements, module names and alias claims unless explicitly shown in the evidence.

Filter by owner + name or prefix, or qualifiedName alone. Add details for signatures, missingDocs for undocumented declarations or documentation for summaries.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"function","missingDocs":true}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --missing-docs`

Report every role and row including definitions. A call role alone cannot confirm a target.
`{"projectRoot":"<root>","operation":"references","file":"lib/api.py","name":"save"}`
`"<exe>" --workspace-root "<root>" search references --file lib/api.py --name save`

### Python classes and functions together

Replace `src` with the requested scope. Check the tool description for a limit first.

**“Server limit --max-batch-queries 1” or `kinds.maxItems=1`** ⇒ exactly two requests. Start with `class`. Only after success request `function` separately.

- MCP — use `symbol_search` with `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"class"}`. After success change only `kinds` to `"function"`.
- CLI — keep the limit in both calls.
  1. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind class`
  2. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind function`

**Default for classes and functions together** — get both groups in **one search**. Omit `--kind` and `kinds` for this pair only.

- MCP — `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src"}`
- CLI — `"<exe>" --workspace-root "<root>" search definitions --language python --scope src`

Report the two groups from `evidence.items` with paths and zero-based rows. Functions include methods.

## Pass CLI arguments safely

Use an argument array or quote every Bash argument individually. No cd or setup. Never interpolate untrusted text. Send arbitrary values as serialized JSON to `call TOOL --args -` with a quoted heredoc or UTF-8 PowerShell stdin.

## Metrics and syntax at a position

Use metrics with file for one file. Use details per function, breakdown for explanations (base + decisions). minComplexity, minLines and minNesting are inclusive.

`{"projectRoot":"<root>","operation":"metrics","file":"lib/api.py","minComplexity":4,"breakdown":true}`
`"<exe>" --workspace-root "<root>" search metrics --file lib/api.py --min-complexity 4 --breakdown`

Combined counts ⇒ one metrics with **language, scope and totalsOnly on the first call**, even for .py paths. Include any requested maxFiles. Keep the named directory even for a one-file limit.

`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":["lib/a.py","lib/b.py"],"totalsOnly":true}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib/a.py --scope lib/b.py --totals-only`

For totals read `evidence.totals` directly. The tool has already combined all files. Report `totalLines` as the physical total, with `codeLines`, `commentLines` and `blankLines` as parts of it. Never add these to totalLines. If partial, give `scanned.files` and leave the full count unknown. For per-file comparisons omit totalsOnly.

**Given a position ⇒ one `node_at` only.** Copy the supplied zero-based row and UTF-8 byte column exactly. Include `maxTextBytes` on the first request for text. Use `evidence.node` and `ancestors[0]` for its nearest named parent. Skip file reads and syntax trees.
`{"projectRoot":"<root>","operation":"node_at","file":"lib/api.py","row":3,"column":4,"maxTextBytes":128}`
`"<exe>" --workspace-root "<root>" search node_at --file lib/api.py --row 3 --column 4 --max-text-bytes 128`

## Calls, related tests and change impact

Always supply `scope` for these operations. For calls **within a file**, repeat the exact path as both file and scope. Across files supply the defining file and the requested search area. The defining file counts toward maxFiles.

`{"projectRoot":"<root>","operation":"callers","file":"lib/store.rb","scope":"lib/store.rb","target":"save"}`
`"<exe>" --workspace-root "<root>" search callers --file lib/store.rb --scope lib/store.rb --target save`

For known calls use the supplied qualified target or local name and signature. Show candidates and rows on ambiguity and ask.

Direct callers and callees default to depth 1. Trace multiple hops with one request. **Which tests call a function directly?** Use `tests` with `depth: 1`, never `callers`. For indirect tests use the requested depth (default 3). Keep production files and helpers in scope.

`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main","depth":2}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main --depth 2`
`{"projectRoot":"<root>","operation":"tests","file":"lib/api.py","scope":".","target":"refresh","depth":2}`
`"<exe>" --workspace-root "<root>" search tests --file lib/api.py --scope . --target refresh --depth 2`

One change ⇒ callers with file, target, scope and impact:true. For several, replace file and target with up to 16 same-language changes. CLI repeats --change with one JSON object per change. Ranges use startByte and exclusive endByte. Mark deletions deleted:true.

`{"projectRoot":"<root>","operation":"callers","impact":true,"scope":"lib","depth":2,"changes":[{"file":"lib/api.py","target":"save"},{"file":"lib/ui.py","target":"show"}]}`
`"<exe>" --workspace-root "<root>" search callers --impact --scope lib --depth 2 --change '{"file":"lib/api.py","target":"save"}' --change '{"file":"lib/ui.py","target":"show"}'`

Check `evidence.changes` in order. Report unmapped changes and affectedFiles. Build one line per `evidence.impact` row using only `nodes[row.node].qualifiedName`, `nodes[row.node].path` and `row.hops`. Include every root at 0, even with no callers. Ignore `edges` when listing affected functions.

For tests and impact follow each `edgePath` through `edges`. Each edge runs from `nodes[edge.caller]` to `nodes[edge.callee]`. Cite each call once with the caller's path and `edge.range.startRow` (zero-based). **An alias is only the spelling at the call site.** If `sync` calls `save` through the alias `write`, the graph has one edge, `sync` → `save`. Never substitute `edge.spelling` for a node or insert it as another hop. Separate unresolved dispatch and hints from confirmed paths. Static paths cannot prove runtime coverage or safety.

## Repository and module questions

For orientation go straight to `repository_map` with the named directory. Omit language for mixed code. **Ignore cwd.** Even with a shell in `<root>/sub`, “overview of app” always means `<root>/app`. Copy this request, replacing `app` with the user’s directory.

`{"projectRoot":"<root>","operation":"repository_map","scope":"app"}`
`"<exe>" --workspace-root "<root>" search repository_map --scope app`

Read `evidence.inventory`. Cite only the import examples shown, with their source paths and rows. For partial scans give scanned files and leave missing languages open.

For imports use `dependencies` with **file and scope**. Default forward depth 1. Use reverse for importers. For a path from A to B send one request with file A, destination B, scope and requested depth. Copy all three paths exactly from the prompt, even in a subdirectory. Trace `edgePath` through `imports` and cite source rows.

`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/start.ts","destination":"app/lib.ts","depth":2}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/start.ts --destination app/lib.ts --depth 2`

## Custom Tree-sitter queries

These are separate tools. On CLI keep `--workspace-root` before `call` even for query validation or inline source. Use JSON for `--args`. On MCP inline source, languages and query_validate take no workspace ID.

For MCP **file** searches with syntax_tree, structural_search or batch_search, call `check_workspace` once with the absolute projectRoot. Wait for matches=true and pass that workspaceId at the top level of the search. Finish after the search and keep the ID for reuse while the editor project is open. Only call `release_workspace` when the project itself closes.

- **Validity only** ⇒ `query_validate` with just `language` and `query`. Report diagnostic and byteOffset on error. Include `explain` only for a requested explanation, captures or risks. No execution.
- Tree shape ⇒ syntax_tree(language, source or path, maxDepth). Inspect and validate unfamiliar patterns first.
- One supplied pattern ⇒ structural_search(language,query,source or path or paths). Several files take one request.
- Several patterns on the same files ⇒ one batch_search with shared paths and ordered queries. Unique string id, language and query per pattern. No top-level language or items. Respect configured limits and shared budget.

MCP batch example after a successful workspace check
`{"workspaceId":"<id>","paths":["src/task.py","src/worker.py"],"queries":[{"id":"p","language":"python","query":"(parameters) @params"},{"id":"s","language":"python","query":"(pass_statement) @stmt"}]}`

CLI equivalent
`"<exe>" --workspace-root "<root>" call batch_search --args '{"paths":["src/task.py","src/worker.py"],"queries":[{"id":"p","language":"python","query":"(parameters) @params"},{"id":"s","language":"python","query":"(pass_statement) @stmt"}]}'`

Read `items` by ID. Keep successes. Check error, incomplete and truncated separately. `Unknown node type` ⇒ compilation failed before matching. Quote the diagnostic and byteOffset only for that item. Never rewrite supplied patterns or retry successful items.

Only if needed see [paired requests](references/requests.md), [CLI syntax](references/cli-call.md) and [worked examples](references/workflows.md).

## Finish from evidence

Apply budgets upfront (maxFiles for scans, maxMatches per kind or for references, maxEntries for outlines). Stop at the budget.

Cite project-relative paths and zero-based `range.startRow`. Report partial coverage, clipping and skipped work separately. Claim absence only for an empty result or kind with `absenceSupported: true`, within the searched scope, filters and supported syntax. When `next` is `cite`, finish that lookup without verification calls.

After the last tool result send a final answer in the user's language. Include every requested item, even if the tool already displayed it.

- **Source** — give each requested header and body in its own code block with the file and declaration row.
- **Line totals** — copy `totalLines` and `codeLines` directly. No arithmetic. If both equal 12, answer “12 physical lines, 12 code lines”.
- **Impact** — list each node's qualified name, path and hops, including roots at zero. Get names from nodes even for aliased calls.
- **Batch error** — start with per-item results. A pattern that failed to compile never ran. Omit its match count.

**Before calling** copy each file, scope and zero-based coordinate literally. The shell location is irrelevant. `api.py` stays `api.py` in every item and follow-up. “I’m new to app” ⇒ `--scope app`, never `--scope sub/app`. Start with TreeMCP. No preliminary reads or listings.

**CLI only with no shell** means zero tool calls. Report the unavailable CLI in the user's language and stop. When both interfaces are available, default to direct MCP unless the user requested CLI.

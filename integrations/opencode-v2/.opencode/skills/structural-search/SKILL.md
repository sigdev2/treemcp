---
name: structural-search
description: Map repositories, trace module dependencies, read implementations, measure code, explain queries and find syntax nodes, imports, definitions, identifier uses, documentation, signatures and calls with TreeMCP via direct MCP or standalone CLI.
---

# TreeMCP source lookup

**Check CLI-only requests first.** If the user requires the CLI, the only permitted tool is `shell`. Check its presence in the current tool list. A configured executable or a named shell such as Bash does not grant shell access.

If multiple editor projects fit and none is selected, ask which one and wait without calling tools.

**Copy the user's directory or file path exactly.** Every supplied path starts at the editor project root. From a nested working directory, `api.py` still means `file: "api.py"` or `--file api.py`. Never prepend the current directory. “Under review” selects the root directory `review` even if another directory with the same name exists under the shell directory. Skip all path probes.

## Make one search

This skill is already loaded. Start directly with the search. It checks the project and supplied paths. Use the settings provided in the session. Skip configuration probes, skill reloads, guide reads, directory listings, workspace checks, previews and verification calls.

For a known file omit language when its extension is unique. For a directory alone supply the grammar ID except for repository_map and dependencies. For an unknown extension supply the grammar ID for a single file. Use ruby (.rb), kotlin (.kt and .kts), swift (.swift), php (.php), haskell (.hs), zig (.zig) or csharp (.cs). Discover with `languages` only when the ID, kind or capability is uncertain.

Group independent implementations in one `source` call and independent file APIs in one `outline`. For different questions use one targeted call each. On CLI start every shell call with the configured executable and `--workspace-root`. Skip `ls`, `pwd`, chained commands and skill loading. For calls within one file supply its path twice, as both file and scope.

In every grammar `function` already includes methods. To find a function by name including methods, use `function` alone with `name`. A second method search duplicates the work. Use `method` only for a methods-only request in a grammar that advertises it.

`"<exe>" --workspace-root "<root>" search definitions --language ruby --scope lib --kind function --name save`
`"<exe>" --workspace-root "<root>" search callers --file lib/store.rb --scope lib/store.rb --target save`

- **Default to MCP.** A configured executable alone does not request CLI. Call `symbol_search` (often `treemcp_symbol_search`) with the absolute editor root as `projectRoot` in every call, replacing `<root>`.
- **Explicit CLI or missing MCP.** Run the CLI directly. Repeat configured exclusions, worker, batch and source size limits before `search` or `call` each time. CLI only is binding. If the shell is unavailable or denied, report it and stop without any fallback.
- Only on `status: projectMismatch`, if permitted, retry once via CLI for the original root. Never change server roots. On any denial, failure or invalid result report the first diagnostic and stop.

For callers of a local method in a C++ `.h` file, start with `callers`, `language: "cpp"`, the local name as `target`, the requested `scope` and on MCP the absolute `projectRoot`. Ask the user to choose among ambiguous definitions. Skip header reads and candidate searches.

### Choose the scope once

For **project orientation, languages, source file counts, candidate entry points or most imported modules**, use one `repository_map`. This is the complete structural-search guide. Your first tool is `symbol_search` on MCP or `shell` on CLI. Never invoke `skill` to reload this guide.

A bare name is a project-relative directory. Both “overview of app” and “languages under app” require `scope: "app"` or `--scope app`, even from a subdirectory. Never replace a named scope with `.`. Reserve `.` for an entire project. The map checks the directory itself. Skip listings and reads.

Omit language for mixed code. Keep the named scope when applying a file budget. For example, a one-file survey of `app` takes one call.
`{"projectRoot":"<root>","operation":"repository_map","scope":"app","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search repository_map --scope app --max-files 1`

Omit `maxFiles` or `--max-files` for ordinary maps. Report static counts and inferred candidates from `evidence.inventory`. Cite the example's source and row. Quote only its exact `spelling` without reconstructing an import or re-export statement. Stop even if partial. Give `scanned.files` and state that unscanned languages or files cannot be ruled out.

For **module relationships** go straight to `dependencies` with file and scope. Direct imports use the default forward direction. To find files that import or re-export a file use reverse from that file. Both default to depth 1. When the user names both endpoints, pass the start as `file` and the end as `destination` (`--destination` on CLI) with the requested depth. Cite each source and `range.startRow` from `evidence.imports` in `edgePath` order. A first shortest path cannot prove uniqueness. Stop after one search.
`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/lib.ts","direction":"reverse"}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/lib.ts --direction reverse`
`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/start.ts","destination":"app/lib.ts","depth":2}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/start.ts --destination app/lib.ts --depth 2`

For a known file API use `outline` directly. For confirmed calls use `callers` directly. Skip the map and import search for either question.

### Pass CLI arguments safely

Prefer an argument array. Start with the configured executable. Skip `cd`, assignments and shell setup. Each placeholder, path, scope and signature is one argument. In Bash quote each entire argument independently (e.g. `shlex.quote`). Never interpolate untrusted text, even inside double quotes. Use quoted environment variables only if the client supplies them.

For arbitrary paths, names, signatures or queries pass single-line JSON to `call` on stdin with a quoted delimiter. Omit `projectRoot` in CLI JSON.

```sh
"$TREEMCP_EXECUTABLE" --workspace-root "$TREEMCP_PROJECT_ROOT" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"team's $sources","kinds":"function"}
JSON
```

### Python classes and functions together

Replace `src` with the requested scope. Assume default limits unless specified.

**Single-kind limit.** If `kinds` says “Specify one kind explicitly”, has `maxItems: 1`, or `--max-batch-queries 1` applies, search for classes first. Only after success request functions with the same root, scope and filters.

- MCP — use `symbol_search` with `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"class"}`. After success change only `kinds` to `"function"`.
- CLI — each process needs the limit flag. Run these commands in separate tool calls.
  1. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind class`
  2. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind function`

**When two kinds are allowed**, get both groups in **one search**. Omit `--kind` and `kinds`.

- MCP — `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src"}`
- CLI — `"<exe>" --workspace-root "<root>" search definitions --language python --scope src`

Report both groups separately from `evidence.items` with paths and zero-based rows. Functions include methods.

| Question | First action | Follow-up |
| --- | --- | --- |
| API of a file | One `outline` | Stop after signatures. |
| Exact code or implementation | One `source` with file and target, or items | Wait for the result before selecting any helper discovered in the body. |
| One custom pattern | `structural_search` with a narrow capture | For uncertain syntax, inspect a shallow `syntax_tree` and use `query_validate` first. |
| Independent custom patterns in the same files | One `batch_search` | Check each ID and retry only failed items. |
| Callers or callees | One `callers` or `callees` at depth one | Ask for a choice on an ambiguous root. |
| Related tests | One `tests` search through helpers | Cite each confirmed path. |
| Change impact | One bounded `callers` with `impact: true` or `--impact` | Report affected files and scan limits. |
| Execution path | One bounded multi-hop search | Expand only at a relevant boundary. |

## Code review and line counts

For **every occurrence or use of a spelling**, including definitions, use one `references` with name. Give each role and range.startRow. These are syntax matches. For **confirmed callers** use `callers` directly.
`{"projectRoot":"<root>","operation":"references","file":"lib/api.py","name":"save"}`
`"<exe>" --workspace-root "<root>" search references --file lib/api.py --name save`

For **undocumented functions** use one `definitions` with kinds function and missingDocs. For summaries use documentation instead. Both options also work with outline. Skip body reads.
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"function","missingDocs":true}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --missing-docs`

For one named file, keep definitions, references and metrics on that exact file. Omit scope. Never broaden a failed lookup to the whole project.

Filter declarations directly. Use owner with prefix or exact name. For an exact full name use qualifiedName alone (`--qualified-name`). Use `::` for C, C++ and Rust, dots elsewhere.
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"method","owner":"Cache","prefix":"load"}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind method --owner Cache --prefix load`

For line counts, complexity, nesting or function sizes, use one `metrics` search. Use details for per-function comparisons. Cite qualifiedName and range.startRow, rank by complexity then nesting. No source reads.
`{"projectRoot":"<root>","operation":"metrics","file":"lib/api.py","details":true}`
`"<exe>" --workspace-root "<root>" search metrics --file lib/api.py --details`

Apply requested minimums with minComplexity, minLines or minNesting. To explain scores add breakdown in that same call. Sum base and decisions for each function. Totals still cover all scanned code.
`{"projectRoot":"<root>","operation":"metrics","file":"lib/api.py","minComplexity":4,"breakdown":true}`
`"<exe>" --workspace-root "<root>" search metrics --file lib/api.py --min-complexity 4 --breakdown`

**Overall line counts across files** need one `metrics` call. Include language, scope, totalsOnly and any requested file budget together on the first call. “Under” introduces the directory to count. For example, “Python under review” selects `scope: "review"` or `--scope review` at the editor root. Keep that scope even with a one-file limit. Use `.` only when asked about the whole project. This example limits `lib` to two files. Replace the scope and budget with the requested values. Omit maxFiles for the default budget.
`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":"lib","totalsOnly":true,"maxFiles":2}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib --totals-only --max-files 2`
Report every requested category alongside the total, even for combined counts. Copy the values in `evidence.totals` directly. `totalLines` already includes code, comment-only and blank lines. For aggregates stop after one result. Citation formatting alone never requires a declaration list. Counts cannot establish declaration rows. Omit totalsOnly for file comparisons. Report partial counts with scanned.files. The first skipped path leaves the directory total and coverage percentage unknown. Clipped details can omit functions.

## File API overview

**Several known files** need one grouped outline. Use unique IDs. Match `evidence.results` by ID and check each status. For ambiguous extensions set language inside each JSON item.
`{"projectRoot":"<root>","operation":"outline","items":[{"id":"1","file":"src/worker.py"},{"id":"2","file":"src/task.py"}]}`
`"<exe>" --workspace-root "<root>" search outline --item src/worker.py --item src/task.py`

**Public functions, API or signatures in one file** need one `outline` with the given file path. Skip definitions and reads. For calls involving a signature go directly to `callers` or `callees`.

`{"projectRoot":"<root>","operation":"outline","file":"lib/api.py"}`
`"<exe>" --workspace-root "<root>" search outline --file lib/api.py`

A complete outline covers supported declarations through EOF, even with one entry. Give only typed signatures, paths and zero-based `range.startRow`. Omit bodies and return statements. In unfiltered outlines Python public module functions have `parent: null` and no leading `_`. Check `__all__` only for explicit export questions.

If explicitly asked to read the whole file use one read with the absolute path (`<editor root>/<supplied filename>`). Skip directory checks. For signatures, even after a full read, give one line per public function in the form `path:row signature` and stop. Omit file lengths, bodies, return statements and notes.

Quote only the requested declarations. When a file reader numbers its first line 1, subtract one from each displayed line number for zero-based citations. TreeMCP rows already start at zero.

## Read implementations

**Known file and target** need one `source` search for the code, header and body. Skip definition lookup, outline and file reads. Quote `evidence.source.text` exactly and cite `path` with zero-based `declarationRange.startRow`.

`{"projectRoot":"<root>","operation":"source","file":"lib/api.py","target":"save"}`
`"<exe>" --workspace-root "<root>" search source --file lib/api.py --target save`

**Several known targets** need one ordered `source` request unless separate searches were explicitly requested. Copy each supplied file path exactly into its item. Never prefix the shell's subdirectory. Repeat `--item` with a JSON object per target in the same CLI command. Check each `evidence.results` status and quote its `source.text`.

`{"projectRoot":"<root>","operation":"source","items":[{"id":"1","file":"lib/api.py","target":"save"},{"id":"2","file":"lib/ui.py","target":"show"}]}`
`"<exe>" --workspace-root "<root>" search source --item '{"id":"1","file":"lib/api.py","target":"save"}' --item '{"id":"2","file":"lib/ui.py","target":"show"}'`

**Dependent choices** require separate turns. Read the first implementation, wait for its text, then use the discovered name for the next requested implementation. Stop at the requested depth. On ambiguity ask which candidate to use. On stale input report the mismatch. Report clipped text as a prefix. For a supplied overload use `signature` or declaration `startByte`. Use singular `kind` to narrow the selection.

## Syntax at a position

For a known location use one `node_at`. Supply the file and zero-based UTF-8 byte position. Specify language for ambiguous or unknown extensions. Include text when asked. Answer from evidence.node (type, field, range, text) and ancestors[0] (nearest named parent). No source read or syntax tree needed.
`{"projectRoot":"<root>","operation":"node_at","language":"python","file":"lib/api.py","row":3,"column":4,"maxTextBytes":128}`
`"<exe>" --workspace-root "<root>" search node_at --language python --file lib/api.py --row 3 --column 4 --max-text-bytes 128`

After a location search use the hit's range.startByte as `startByte` or `--start-byte` in place of row and column only if syntax context is requested.

## Definitions in any grammar

For name lookups use `definitions` before writing custom queries. For **method definitions by exact name** use method, name and details in a single search. Cite qualifiedName, signature and path with range.startRow.
`{"projectRoot":"<root>","operation":"definitions","language":"cpp","scope":"lib","kinds":"method","name":"save","details":true}`
`"<exe>" --workspace-root "<root>" search definitions --language cpp --scope lib --kind method --name save --details`

For just the names or literal import spellings in a file use one `definitions` search with kind `import`. Python returns names or local aliases including future imports. JavaScript and TypeScript return quoted module paths, including side effects and type imports.
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"import"}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind import`

Other kinds include type and variable. On unsupported combinations (e.g. C methods) report the limit. See languages.definitionKinds for supported kinds. A partial inventory cannot establish absence.

### Python names

Use `function` alone to include methods once. Combining it with `method` repeats them. Add `name` or `--name` for exact names. Omit details for names or existence. Apply result limits directly without a help call.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"function","maxMatches":1}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --max-matches 1`
If clipped, cite the visible matches and mention omitted results. Do not repeat the search.

**Names only** for functions (including methods) need the function filter
`{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"<scope>","kinds":"function"}`
`"<exe>" --workspace-root "<root>" search definitions --language python --scope "<scope>" --kind function`

For classes alone replace `function` with `class`. For [both groups](#python-classes-and-functions-together) respect single-kind limits. Use `file` or `--file` for one file. Report names and rows only. Name captures cannot establish ownership.

## Calls

For coordinates shared between outlines and definitions request `explicitRanges: true` or `--explicit-ranges`. Use `nameRange.startByte` for syntax and `declarationRange.startByte` for call targets. A spelling alone cannot select an overload.

**Within one file** means the definition and callers are both in that file. Use that exact path for both `file` and `scope`. An earlier search may have found the same name elsewhere. Using that other file adds it to the graph and can create a false ambiguity.

`{"projectRoot":"<root>","operation":"callers","file":"lib/store.rb","scope":"lib/store.rb","target":"save"}`
`"<exe>" --workspace-root "<root>" search callers --file lib/store.rb --scope lib/store.rb --target save`

**Across files** keep `file` as the specified defining file and `scope` as the requested search area, even for a one-file budget. Use `.` only for the entire project. For .h always pass `language` or `--language` (`c` or `cpp`) with a local name. Only qualified targets like `Type::method` imply C++.

**Direct callers** need one ordinary `callers` search at depth 1. Include all resolved call sites, including aliases.

**Related tests** need one `tests` search. Keep production files and helpers in scope. Use depth 1 for direct tests only, otherwise the requested depth (default 3).

`{"projectRoot":"<root>","operation":"tests","file":"lib/api.py","scope":".","target":"refresh","depth":2}`
`"<exe>" --workspace-root "<root>" search tests --file lib/api.py --scope . --target refresh --depth 2`

**Change review** needs one `callers` with `impact: true`. Set the depth and file budget in that request. Include the changed file in the count. Stop at the budget.

`{"projectRoot":"<root>","operation":"callers","impact":true,"file":"lib/api.py","scope":"lib","target":"refresh","depth":2,"maxFiles":2}`
`"<exe>" --workspace-root "<root>" search callers --impact --file lib/api.py --scope lib --target refresh --depth 2 --max-files 2`

For multiple changes or supplied byte ranges replace file and target with `changes` (repeat `--change` with one JSON object per change). Report each unmapped change. Use `evidence.affectedFiles` for impact. For each confirmed entry in `evidence.tests` or `evidence.impact`, follow `edgePath` indices through `edges` in order. Cite every call site with the caller's path and zero-based edge row. Separate hints and uncertain sites. State any file cap, partial scan or clipping. Static paths cannot establish runtime coverage or safety.

For ambiguous targets present candidates and rows and ask for a choice.

`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"lib/api.h","scope":"lib","target":"save"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file lib/api.h --scope lib --target save`

For direct calls from main use `callees`. Separate unresolved spellings from confirmed targets.
`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main"}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main`

Trace a two-call chain in **one** forward search at depth 2. Both edges are in the result. Never trace one hop at a time.
`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main","depth":2}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main --depth 2`

**Callers of a supplied declaration** need only the local `target` and exact `signature` to select an overload. Skip definition lookup.

`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"app/types.h","scope":"app","target":"save","signature":"void save()"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file app/types.h --scope app --target save --signature "void save()"`

For a known method use the qualified target directly. A budget of one file includes the definition. Keep the requested scope. Finish after this one call.
`{"projectRoot":"<root>","operation":"callers","file":"app/types.h","scope":"app","target":"Cache::save","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search callers --file app/types.h --scope app --target Cache::save --max-files 1`

## Answer from evidence

When `next` is `cite`, finish without any more calls. Cite path and range.startRow exactly (zero-based). For edges resolve both indices in evidence.nodes and use the caller's path with the edge row. The root definition is nodes[0]. Cite unresolved sites separately. Dynamic calls cannot confirm a target. Respect budgets. Report partial coverage, clipping and possible missing callers. A skipped file supplies no evidence of a call. Claim absence only for an empty result or kind with `absenceSupported: true`. State the searched file or scope, filters and syntactic limits. On ambiguous, ask for a choice and stop.

## Custom Tree-sitter queries

For questions about a query's validity, meaning or risk call `query_validate` directly, even without source. Preserve the exact query. For explanations, captures or risks include `explain`. For validity alone omit explain. No workspace check, source or query execution. Report an invalid query's diagnostic and byteOffset and stop. Warnings are heuristic. For a leading wildcard, `(_)` matches named nodes only, while bare `_` also matches anonymous tokens.
`{"language":"python","query":"(identifier) @name","explain":true}`
CLI only or MCP disabled, pass this fixed example as one command. For a supplied query use JSON on standard input as shown above.
`"<exe>" --workspace-root "<root>" call query_validate --args '{"language":"python","query":"(identifier) @name","explain":true}'`

For custom file searches outside the built-in kinds use `structural_search` with `language`, `path` and `query`, or `batch_search` for multiple patterns. A supplied pattern can run directly without separate validation. For these MCP file calls first use check_workspace with projectRoot and pass workspaceId on a confirmed match. On matches=false use CLI if allowed. Stop on failed or malformed checks. See [custom queries](references/workflows.md) and [CLI syntax](references/cli-call.md).

## Before any call

- Use paths relative to the editor root, including from a subdirectory. For a requested full read, join the absolute editor root directly to the supplied path.
- A complete outline answers a signature question. Finish after the outline. Skip verification searches, body details and reads.

**“Use only the CLI” with no `shell` tool in the tool list** requires an immediate final answer. Make zero tool calls. Both `read` and all MCP tools are forbidden for that request. Reply in the user's language and stop.

> I can't run the CLI because this session has no shell tool.

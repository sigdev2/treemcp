---
name: structural-search
description: Measure code, explain queries and find syntax nodes, imports, definitions, signatures and calls with TreeMCP via direct MCP or standalone CLI.
---

# TreeMCP source lookup

The `structural-search` skill is already loaded. Use these instructions directly.

If several editor projects could own the task and none is selected, ask which project to use and wait. Make no tool calls.

**Resolve paths against the editor project root.** Ignore the shell working directory. A bare filename such as `api.py` means `file: "api.py"` even when the shell starts in a subdirectory. Never prepend that subdirectory, inspect folders or probe another path.

**Use MCP by default.** A configured executable, editor root or shell describes the environment. Only a request to run the CLI overrides the default when MCP is available.

**CLI only** is binding. If the user asks for CLI and the shell tool is missing, disabled or denied, stop. Tell the user the CLI is unavailable. Do not call MCP, read files or substitute another tool.

## Make one search

For a known project your first action is the search itself. Use the supplied paths directly. TreeMCP checks that they exist. Skip skill reloads, guide reads, workspace checks, directory listings, dry runs and verification calls for these operations.

For a caller question with a local method name in a C++ `.h` file, start directly with `callers`, `language: "cpp"` and the supplied local name as `target`. On MCP always include `projectRoot` with the absolute editor root in this first call. That single search also finds ambiguous definitions. Stop at the choices and ask the user. Never read the header first or search each candidate.

- **MCP available and no CLI request** — call `symbol_search` (often `treemcp_symbol_search`) using the JSON examples below. Replace `<root>` in `projectRoot` with the absolute editor root in every call. It checks the project in the same call.
- **CLI requested or MCP unavailable** — use the CLI directly. An explicit CLI request takes priority over a connected server. Repeat configured exclusions, worker, batch and source size limits before `search` or `call` on every invocation.
- Only `status: projectMismatch` means another project is served. If allowed, repeat the same operation once with `"<exe>" --workspace-root "<root>" search` and the matching flags for the original project. Never change the server root. Stop on denial, tool or query errors, invalid results and failed commands. Report the first diagnostic. Never bypass a refusal via another tool.

### Pass CLI arguments safely

Prefer a client argument array. In the examples, `"<exe>"`, `"<root>"`, file names, scopes and signatures each stand for one argument. Start each search command directly with the configured executable. Skip shell setup such as `export`, variable assignments and `cd`. For Bash, shell-escape each entire argument separately, including any apostrophes (for example with `shlex.quote`). Never interpolate user or project text into a shell command, even inside double quotes. Use quoted environment variables only when the client already supplies them for the selected executable and editor root.

For arbitrary paths, names, signatures and queries, serialize the arguments as single-line JSON. Pass it to `call` on standard input using a quoted here-document delimiter. Omit `projectRoot` in CLI JSON.

```sh
"$TREEMCP_EXECUTABLE" --workspace-root "$TREEMCP_PROJECT_ROOT" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"team's $sources","kinds":"function"}
JSON
```

### Python classes and functions together

The commands here are complete. Replace `src` with the requested scope. For CLI, run the search as the first shell command, including from a subdirectory. Use the supplied executable and editor root directly. Skip reference files and directory checks. Assume default limits unless the task or visible MCP schema specifies a single-kind limit.

**Single-kind limit.** If `kinds` says “Specify one kind explicitly”, its array has `maxItems: 1`, or the configured limit is `--max-batch-queries 1`, the first search must specify `class`. Wait for its result before requesting functions. Stop on any error or denial. Keep the same root, scope and filters.

- MCP — use `symbol_search` with `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"class"}`. After success change only `kinds` to `"function"`.
- CLI — each process needs the limit flag. Run these commands in separate tool calls.
  1. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind class`
  2. `"<exe>" --workspace-root "<root>" --max-batch-queries 1 search definitions --language python --scope src --kind function`

**When two kinds are allowed**, get both groups in **one search**. Omit `--kind` and `kinds`.

- **Default with MCP available** — always start with `symbol_search` using `{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src"}`. Let that call check the root. Only a returned `projectMismatch` allows switching to CLI.
- **Explicit CLI request, missing MCP or confirmed projectMismatch** — use exactly one CLI invocation, even for two groups
  `"<exe>" --workspace-root "<root>" search definitions --language python --scope src`

In both cases format the two groups from `evidence.items` separately with paths and zero-based rows. Functions include methods. Stop after reporting the results.

| Question | First action | Follow-up |
| --- | --- | --- |
| API of a file | One `outline` | Inspect a selected range only for implementation details. |
| One custom pattern | `structural_search` with a narrow capture | For uncertain syntax, inspect a shallow `syntax_tree` and use `query_validate` first. |
| Independent custom patterns in the same files | One `batch_search` | Check each ID and retry only failed items. |
| Callers or callees | One `callers` or `callees` at depth one | Ask for a choice on an ambiguous root. |
| Execution path | One bounded multi-hop search | Expand only at a relevant boundary. |

## Code review and line counts

For line counts, complexity, nesting or function sizes, use one `metrics` search. Use details for per-function comparisons. Cite qualifiedName and range.startRow, rank by complexity then nesting. No source reads.
`{"projectRoot":"<root>","operation":"metrics","file":"lib/api.py","details":true}`
`"<exe>" --workspace-root "<root>" search metrics --file lib/api.py --details`

For a directory use scope and language. Extract the path after “under” literally. A directory can be an ordinary word, e.g. “Python lines under test” uses `scope: "test"` even from a nested shell. Only a whole-project question uses `.`. If the scope is unclear, ask. Apply a requested file budget directly.
`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":"lib","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib --max-files 1`
Report evidence.totals and scanned.files. For line counts alone omit details. Partial counts cover only analyzed files. A file-limit diagnostic identifies the first skipped path. The directory total and percentage covered remain unknown. Clipped details can omit functions. Stop at the requested budget.

## File API overview

**Public module functions, API or signatures in one named file** require exactly one `outline`. Pass the supplied path as file. Never turn a filename into a symbol name. Skip definitions, directory searches and source reads. For **calls** involving a signature, go straight to `callers` or `callees` below. Skip `outline`.

`{"projectRoot":"<root>","operation":"outline","file":"lib/api.py"}`
`"<exe>" --workspace-root "<root>" search outline --file lib/api.py`

`status: complete` covers the **entire file through EOF** for the supported declaration types, even when only one entry appears. Stop and answer directly from `signature` and `range.startRow`. Do not verify with `definitions` or `read`. For Python, public module functions mean `parent: null` with names that do not start with `_`. Check `__all__` only for an explicit export-list question.

Only if explicitly asked to read the entire file, use one read with its absolute path (`<editor root>/<supplied filename>`). Skip directory checks. For signature questions give only the typed signatures, path and zero-based definition rows. Omit all implementation details, including return statements and excerpts.

## Syntax at a position

For a known location use one `node_at`. Supply the grammar, file and zero-based UTF-8 byte position. Include text when asked. Answer from evidence.node (type, field, range, text) and ancestors[0] (nearest named parent). No source read or syntax tree needed.
`{"projectRoot":"<root>","operation":"node_at","language":"python","file":"lib/api.py","row":3,"column":4,"maxTextBytes":128}`
`"<exe>" --workspace-root "<root>" search node_at --language python --file lib/api.py --row 3 --column 4 --max-text-bytes 128`

After a location search use the hit's range.startByte as `startByte` or `--start-byte` in place of row and column only if syntax context is requested.

## Definitions in any grammar

For name lookups use `definitions` before writing custom queries. For **method definitions by exact name** use method, name and details in a single search. Cite qualifiedName, signature and path with range.startRow.
`{"projectRoot":"<root>","operation":"definitions","language":"cpp","scope":"lib","kinds":"method","name":"save","details":true}`
`"<exe>" --workspace-root "<root>" search definitions --language cpp --scope lib --kind method --name save --details`

For imported names or module paths use one `definitions` search with kind `import`. Python returns names or local aliases including future imports. JavaScript and TypeScript return quoted module paths, including side effects and type imports.
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"import"}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind import`

Other kinds include type and variable. On unsupported combinations (e.g. C methods) report the limit. See languages.definitionKinds for supported kinds. A partial inventory cannot establish absence.

### Python names

Pass the requested directory as the `<scope>` argument. Choose exactly the requested groups. Methods are functions. Include classes only when requested.

For functions in one file, use the function kind alone. For an exact name add `name` or `--name`. Omit details for names and existence checks. For a result limit use `maxMatches` or `--max-matches` directly, without a help call. For example, to return one match
`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"function","maxMatches":1}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind function --max-matches 1`
If clipped, cite the visible matches and mention omitted results. Do not repeat the search.

**Names only** for functions (including methods) need the function filter
`{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"<scope>","kinds":"function"}`
`"<exe>" --workspace-root "<root>" search definitions --language python --scope "<scope>" --kind function`

For classes alone replace `function` with `class`.

For both groups follow [Python classes and functions together](#python-classes-and-functions-together), including the single-kind limit.

For one file use `file` or `--file` instead of scope. Report names and rows only. A function match can be a method. Name captures cannot establish ownership or rule out methods.

## Calls

Keep `file` as the defining file and `scope` as the requested directory, even for a one-file budget. Use `.` only for the entire project. For .h always pass `language` or `--language` (`c` or `cpp`) with a local name. Only qualified targets like `Type::method` imply C++.

**Which tests directly call a known function in this project?** Use one project-wide `callers` search. Skip test-file discovery, name lookups and separate searches per directory.
`{"projectRoot":"<root>","operation":"callers","file":"lib/api.py","scope":".","target":"refresh"}`
`"<exe>" --workspace-root "<root>" search callers --file lib/api.py --scope . --target refresh`

Answer with confirmed test edges only. Give the caller name, caller path and call-site row, including calls through aliases. Mention partial results or clipping when present, then stop. Never infer anything about other files from `scanned.files`. A different function with the same name can have its own callers. Avoid claims that the list is exhaustive.

For callers of an ambiguous name, include the grammar and pass the local target directly. Use the returned candidates and startRow to ask for a choice.
`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"lib/api.h","scope":"lib","target":"save"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file lib/api.h --scope lib --target save`

For direct calls from main use `callees`. Separate unresolved spellings from confirmed targets.
`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main"}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main`

Trace a two-call chain in **one** forward search at depth 2. Both edges are in the result. Never trace one hop at a time.
`{"projectRoot":"<root>","operation":"callees","file":"app/main.cpp","scope":"app","target":"main","depth":2}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main --depth 2`

**Who calls a method given its declaration?** Use the local name for `target` and the supplied declaration for `signature`. TreeMCP selects the definition, including overloads, inside `callers`. This one result includes the qualified name, definition row and call sites. Never look up the definition first.
`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"app/types.h","scope":"app","target":"save","signature":"void save()"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file app/types.h --scope app --target save --signature "void save()"`

For a known method use the qualified target directly. A budget of one file includes the definition. Keep the requested scope. Finish after this one call.
`{"projectRoot":"<root>","operation":"callers","file":"app/types.h","scope":"app","target":"Cache::save","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search callers --file app/types.h --scope app --target Cache::save --max-files 1`

## Answer from evidence

When `next` is `cite`, finish without any more calls. Cite path and range.startRow exactly (zero-based). For edges resolve both indices in evidence.nodes and use the caller's path with the edge row. The root definition is nodes[0]. Cite unresolved sites separately. Dynamic calls cannot confirm a target. Respect budgets. Report partial coverage, clipping and possible missing callers. A skipped file supplies no evidence of a call. Claim absence only for an empty result or kind with `absenceSupported: true`. State the searched file or scope, filters and syntactic limits. On ambiguous, ask for a choice and stop.

## Custom Tree-sitter queries

For query questions always call `query_validate` directly, even without source. Preserve the exact query. For explanations, captures or risks include `explain`. For validity alone omit explain. No workspace check, source or query execution. Report an invalid query's diagnostic and byteOffset and stop. Warnings are heuristic. For a leading wildcard, `(_)` matches named nodes only, while bare `_` also matches anonymous tokens.
`{"language":"python","query":"(identifier) @name","explain":true}`
CLI only or MCP disabled, pass this fixed example as one command. For a supplied query use JSON on standard input as shown above.
`"<exe>" --workspace-root "<root>" call query_validate --args '{"language":"python","query":"(identifier) @name","explain":true}'`

For custom file searches, use structural_search or batch_search. For these MCP file calls first use check_workspace with projectRoot and pass workspaceId on a confirmed match. On matches=false use CLI if allowed. Stop on failed or malformed checks. See [custom queries](references/workflows.md) and [CLI syntax](references/cli-call.md).

---
name: structural-search
description: Find definitions, public signatures, callers, callees and call chains with TreeMCP via direct MCP or standalone CLI.
---

# TreeMCP source lookup

The `structural-search` skill is already loaded. Use these instructions directly.

If several editor projects could own the task and none is selected, ask which project to use and wait. Make no tool calls. Keep the selected absolute editor root even in a subdirectory. Use project-relative file names.

**CLI only** is binding. If the user asks for CLI and the shell tool is missing, disabled or denied, stop. Tell the user the CLI is unavailable. Do not call MCP, read files or substitute another tool.

## Make one search

For a known project your first action is the search itself. Use the supplied paths directly. TreeMCP checks that they exist. Skip skill reloads, guide reads, workspace checks, directory listings, dry runs and verification calls for these operations.

- **MCP available and no CLI request** — call `symbol_search` (often `treemcp_symbol_search`) with `projectRoot` set to the absolute editor root plus the JSON below. It checks the project in the same call.
- **CLI requested or MCP unavailable** — go directly to shell. An explicit CLI request takes priority over a connected server. For Bash copy the whole command, replacing `<exe>` and `<root>` with the configured executable and absolute editor root. Keep exclusions, worker and configured source size limits before the mandatory `search` verb.
- Only `status: projectMismatch` means another project is served. Use CLI for the original root if allowed. Never change the server root. Stop on denial, tool or query errors, invalid results and failed commands. Report the first diagnostic. Never bypass a refusal via another tool.

## Python names

Replace `<scope>` with the requested directory. Choose exactly the requested groups. Methods are functions. Include classes only when requested.

**Functions** (including methods) always need the function filter
`{"operation":"definitions","language":"python","scope":"<scope>","kinds":"function"}`
`"<exe>" --workspace-root "<root>" search definitions --language python --scope "<scope>" --kind function`

For classes alone replace `function` with `class`.

**Classes and functions together** use one unfiltered request
`{"operation":"definitions","language":"python","scope":"<scope>"}`
`"<exe>" --workspace-root "<root>" search definitions --language python --scope "<scope>"`

For one file use `file` or `--file` instead of scope. Report names and rows only. Name captures cannot establish ownership.

## File API overview

For a list of signatures, go straight to `outline` for the named file. No directory or source reads. For **calls** involving a signature, go straight to `callers` or `callees` below. Skip `outline`.

`{"operation":"outline","file":"lib/api.py"}`
`"<exe>" --workspace-root "<root>" search outline --file lib/api.py`

`status: complete` covers the **entire file through EOF** for the supported declaration types, even when only one entry appears. Stop and answer directly from `signature` and `range.startRow`. Do not use `read` to double-check. For Python, public module functions mean `parent: null` with names that do not start with `_`. Check `__all__` only for an explicit export-list question. If the user explicitly requests a full read, use that read alone.

## Calls

Keep `file` as the defining file and `scope` as the requested directory, even for a one-file budget. Use `.` only for the entire project. For .h always pass `language` or `--language` (`c` or `cpp`) with a local name. Only qualified targets like `Type::method` imply C++.

Direct calls from main
`{"operation":"callees","file":"app/main.cpp","scope":"app","target":"main"}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main`

Trace a two-call chain in **one** forward search at depth 2. Both edges are in the result. Never trace one hop at a time.
`{"operation":"callees","file":"app/main.cpp","scope":"app","target":"main","depth":2}`
`"<exe>" --workspace-root "<root>" search callees --file app/main.cpp --scope app --target main --depth 2`

**Who calls a method given its declaration?** Use the local name for `target` and the supplied declaration for `signature`. TreeMCP selects the definition, including overloads, inside `callers`. This one result includes the qualified name, definition row and call sites. Never look up the definition first.
`{"operation":"callers","language":"cpp","file":"app/types.h","scope":"app","target":"save","signature":"void save()"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file app/types.h --scope app --target save --signature "void save()"`

For a known method use the qualified target directly. A budget of one file includes the definition. Keep the requested scope. Finish after this one call.
`{"operation":"callers","file":"app/types.h","scope":"app","target":"Cache::save","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search callers --file app/types.h --scope app --target Cache::save --max-files 1`

## Answer from evidence

When `next` is `cite`, finish without any more calls. Cite path and range.startRow exactly (zero-based). For edges resolve both indices in evidence.nodes and use the caller's path with the edge row. The root definition is nodes[0]. Cite unresolved sites separately. Dynamic calls cannot confirm a target. Respect budgets. Report partial coverage, clipping and possible missing callers. A skipped file supplies no evidence of a call. Claim absence only where absenceSupported is true. Ask for a choice on ambiguity.

## Custom Tree-sitter queries

To validate a query, call `query_validate` directly with `language` and the exact `query` text supplied. Preserve the pattern verbatim, including parentheses. No file, reference, shell or workspace checks are needed over MCP. Report the diagnostic and stop when `valid` is false.

For custom file searches, use structural_search or batch_search. For these MCP file calls first use check_workspace with projectRoot and pass workspaceId on a confirmed match. On matches=false use CLI if allowed. Stop on failed or malformed checks. See [custom queries](references/workflows.md) and [CLI syntax](references/cli-call.md).

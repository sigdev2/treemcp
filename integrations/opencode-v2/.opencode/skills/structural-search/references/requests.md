# Additional TreeMCP requests

Each pair shows the arguments for MCP `symbol_search` followed by the
equivalent Bash command. Choose one interface. Substitute the absolute
editor root and configured executable, preserving any configured limits.
Use an argument array or [safe shell quoting](cli-call.md) for actual inputs.
For the evidence returned by each operation see [worked examples](workflows.md).

## Signatures and implementations

For [grouped outlines and implementations](../SKILL.md#signatures-and-implementations)
use up to 16 items with unique nonblank string IDs. CLI outline assigns
IDs from "1". To specify custom IDs or a grammar per file, use
`call symbol_search` with JSON. For a single [source selection](../SKILL.md#signatures-and-implementations)
use file and target directly.

## Definition filters and occurrences

Use one grammar per definitions, references or metrics search.
Unique extensions select the grammar, including .rb (ruby), .kt and .kts
(kotlin), .swift (swift), .php (php), .hs (haskell), .zig (zig) and .cs
(csharp). For .h select c or cpp explicitly unless a target with `::`
already identifies C++. Use `languages` for the installed catalog.
Owner filters cannot select imports. Preserve literal quotes in results.

`{"projectRoot":"<root>","operation":"definitions","file":"lib/api.py","kinds":"method","owner":"Cache","prefix":"load"}`
`"<exe>" --workspace-root "<root>" search definitions --file lib/api.py --kind method --owner Cache --prefix load`

## Counts and positions

For [node text](../SKILL.md#metrics-and-syntax-at-a-position) specify a UTF-8 byte budget.

`{"projectRoot":"<root>","operation":"metrics","language":"python","scope":"lib","totalsOnly":true,"maxFiles":2}`
`"<exe>" --workspace-root "<root>" search metrics --language python --scope lib --totals-only --max-files 2`

## Calls, tests and impact

For known methods use the supplied qualified target. For overloads use
the local name and signature together. Use `explicitRanges` on definitions
or outline for subsequent selections by `nameRange.startByte` (syntax)
or `declarationRange.startByte` (call target). The one-graph limit per
session excludes `dryRun` requests.

`{"projectRoot":"<root>","operation":"callers","language":"cpp","file":"app/types.h","scope":"app","target":"save","signature":"void save()"}`
`"<exe>" --workspace-root "<root>" search callers --language cpp --file app/types.h --scope app --target save --signature "void save()"`

## Maps and dependencies

For partial maps give the scanned files and leave other languages open.
For dependencies cite source paths, spellings and rows from `imports`.
The returned shortest path need not be unique.

`{"projectRoot":"<root>","operation":"repository_map","scope":"app","maxFiles":1}`
`"<exe>" --workspace-root "<root>" search repository_map --scope app --max-files 1`

`{"projectRoot":"<root>","operation":"dependencies","scope":"app","file":"app/lib.ts","direction":"reverse"}`
`"<exe>" --workspace-root "<root>" search dependencies --scope app --file app/lib.ts --direction reverse`

## Custom tools

For an explanation, add `explain`. Warnings are heuristic. `(_)` selects
named nodes, bare `_` also matches anonymous tokens. In batch results,
inspect `error`, `incomplete` and `truncated` separately on every item.
A compilation error has a diagnostic and byte offset, with no search.

The following examples use separate tools. For MCP use the JSON argument
object from the CLI command. For file queries add the workspace ID from a
successful `check_workspace` call as in the [batch example](../SKILL.md#custom-tree-sitter-queries). CLI always
uses the editor root and omits the ID.

`{"language":"python","query":"(identifier) @name","explain":true}`
`"<exe>" --workspace-root "<root>" call query_validate --args '{"language":"python","query":"(identifier) @name","explain":true}'`
`"<exe>" --workspace-root "<root>" call syntax_tree --args '{"language":"python","source":"x + y","maxDepth":3}'`
`"<exe>" --workspace-root "<root>" call structural_search --args '{"language":"python","paths":["src/task.py","src/worker.py"],"query":"(parameters) @params"}'`

## Literal values in Bash

When both environment variables are provided by the client, keep them
quoted and supply serialized JSON on stdin. The quoted delimiter keeps
the apostrophe and dollar sign in the directory name literal.

```sh
"$TREEMCP_EXECUTABLE" --workspace-root "$TREEMCP_PROJECT_ROOT" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"team's $sources","kinds":"function"}
JSON
```

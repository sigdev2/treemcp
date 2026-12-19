# Worked TreeMCP calls

Each block shows MCP `tools/call` parameters. In OpenCode call the corresponding
advertised tool with just the `arguments` object. These paths assume the
TreeMCP `tests/fixtures/opencode` directory is the editor project root.
Use your own project's paths and results. For the [CLI equivalents](cli-call.md)
omit the session ID and projectRoot.

When needed, discover grammars with `{"name":"languages","arguments":{}}`.
For built-in searches a unique extension selects the grammar. For a directory
give its language ID, for example `csharp` for C# or `kotlin` for both Kotlin
extensions. Choose `c` or `cpp` for a shared header. When the construct falls
outside `definitionKinds`, use a custom pattern such as `(block) @body` for
a Ruby brace block with `language` set to `ruby`.
For custom file queries and syntax trees send e.g.
`{"name":"check_workspace","arguments":{"projectRoot":"/example/Project B"}}`
with the actual absolute editor root. Replace `<id>` with the returned
`workspaceId` only on a confirmed match.

## How do I run a custom Python pattern?

For a known pattern go straight to the search. The `@name` capture gives
`refresh` at row 1 (line 2) in `src/worker.py`.

```json
{
  "name": "structural_search",
  "arguments": {
    "workspaceId": "<id>",
    "language": "python",
    "path": "src/worker.py",
    "query": "(function_definition name: (identifier) @name)",
    "maxMatches": 5
  }
}
```

If unsure about Python node types, first inspect a small example. Its
`function_definition` has an `identifier` child. Validate the pattern before
using it on files. Neither call takes a project ID.

```json
{
  "name": "syntax_tree",
  "arguments": {
    "language": "python",
    "source": "def refresh(self): pass",
    "maxDepth": 2
  }
}
```

```json
{
  "name": "query_validate",
  "arguments": {
    "language": "python",
    "query": "(function_definition name: (identifier) @name)"
  }
}
```

Proceed on `valid: true`. For example, `(missing_node)` gives an unknown
node at byte offset 1. Correct the node type in the active transport.

For a qualified C++ call, filter both identifiers to exclude
`other::connect`. The matching `QObject::connect` is at row 1.

```json
{
  "name": "structural_search",
  "arguments": {
    "workspaceId": "<id>",
    "language": "cpp",
    "path": "src/widget.cpp",
    "query": "((call_expression function: (qualified_identifier scope: (namespace_identifier) @owner name: (identifier) @method)) (#eq? @owner \"QObject\") (#eq? @method \"connect\"))",
    "maxMatches": 5
  }
}
```

## Run two supplied Tree-sitter patterns over the same files

For a Python class and function inventory use a single `symbol_search`
with operation `definitions`, language `python` and scope `src` at default limits.
Use the batch below when the user supplied these specific query patterns.
Share the paths and give each pattern a unique ID and its own grammar.
Here `functions` finds `dispatch` at `src/task.py:0` and `refresh` at
`src/worker.py:1`. The `classes` group contains `Worker` at `src/worker.py:0`.
These are name captures. Two names in the same file do not establish
that one encloses the other. For an inventory, report these groups and stop.
If one item fails, keep the other item's evidence and check its flags.
An invalid query reports its own error and byte offset. Distinguish this
from a valid pattern with zero matches. Earlier items have priority under
the shared match budget.

```json
{
  "name": "batch_search",
  "arguments": {
    "workspaceId": "<id>",
    "paths": ["src"],
    "queries": [
      {"id":"functions","language":"python","query":"(function_definition name: (identifier) @name)"},
      {"id":"classes","language":"python","query":"(class_definition name: (identifier) @name)"}
    ],
    "maxTotalMatches": 10
  }
}
```

## What functions does one module declare?

For the following symbol searches replace <root> with the absolute editor
project root. Omit projectRoot for CLI. Read entries, nodes and edges
inside evidence. For a signature overview, request just the outline.

```json
{"name":"symbol_search","arguments":{"operation":"outline","projectRoot":"<root>","language":"python","file":"src/task.py"}}
```

The complete result contains one top-level function. Answer
`def dispatch():` at `src/task.py:0`. Even a short outline includes
class declarations when present. An explicit export list or a re-export
would require separate evidence if the user asks about runtime visibility.

For several independent overviews send one `symbol_search` with
`{"projectRoot":"<root>","operation":"outline","items":[{"id":"a","file":"src/task.py"},{"id":"b","file":"src/worker.py"}]}`.
Read `evidence.results` in order and check each status. Set `language` on
an item when its extension is ambiguous. To locate names and declarations
in the same result use `explicitRanges: true`. For combined line counts
across files use `metrics` with `scope`, `language` and `totalsOnly: true`.

## Which method on this unfamiliar class exposes a clear operation, and who calls it?

The header belongs to a C++ project. Start with its outline.

```json
{"name":"symbol_search","arguments":{"operation":"outline","projectRoot":"<root>","language":"cpp","file":"navigation/cache.h"}}
```

Under `Cache`, the signatures are `static int size()` and `static void clear()`.
For an API overview stop here. A signature alone cannot establish what the
method does at runtime. To trace callers, select the second function.
Its entry gives `qualifiedName: "Cache::clear"` and `range.startByte: 79`
(row 7, column 4). Copy the absolute byte offset, even when the editor
displays line 8. Use the value from the current file.

Now request incoming calls. This example deliberately limits the scan to
two files including the root to show how to report partial evidence.

```json
{"name":"symbol_search","arguments":{"operation":"callers","projectRoot":"<root>","language":"cpp","file":"navigation/cache.h","target":"Cache::clear","startByte":79,"depth":1,"scope":["navigation"],"maxFiles":2}}
```

The edge has `caller: 1` and `callee: 0`. Look up those indices in `nodes`
and cite the edge's range. An example answer is

> `reset` calls `Cache::clear` in `navigation/jobs.cpp` at zero-based row 4
> (line 5). The same file has `other.clear()` at row 10 (line 11). Its
> dispatch is unresolved (`dynamic`), so I can't count it as another caller.
> The scan was partial. It read `navigation/cache.h` and
> `navigation/jobs.cpp` but the two-file limit skipped `navigation/start.cpp`.
> There may be more callers.

If the user needs complete coverage and allows a wider scan, increase
the file budget and recheck the flags.

## Who calls a known method within a one-file budget?

Start directly from the supplied definition. Keep the requested directory
in `scope` and apply the budget to the graph itself.

```json
{"name":"symbol_search","arguments":{"operation":"callers","projectRoot":"<root>","language":"cpp","file":"navigation/cache.h","scope":["navigation"],"target":"Cache::clear","depth":1,"maxFiles":1}}
```

> The scan reached its limit after reading only `navigation/cache.h`.
> It found `Cache::clear` at row 7 and no callers in that file.
> Other files may contain callers.

## How can main reach the cache?

For **direct calls only**, use depth 1.

```json
{"name":"symbol_search","arguments":{"operation":"callees","projectRoot":"<root>","language":"cpp","file":"navigation/start.cpp","scope":["navigation"],"target":"main","depth":1}}
```

`main` calls `reset` at `navigation/start.cpp:4`. Row 2 is the definition
of `main`. For a **two-hop chain**, start with the following request
instead. It includes the intermediate call in the same result.

```json
{"name":"symbol_search","arguments":{"operation":"callees","projectRoot":"<root>","language":"cpp","file":"navigation/start.cpp","target":"main","depth":2,"scope":["navigation"]}}
```

The edges give `main` → `reset` → `Cache::clear`. The call sites are
`navigation/start.cpp` and `navigation/jobs.cpp`, both at row 4 (line 5).
This describes a syntactic call path. Runtime execution depends on the program.

## Look up a method and inspect its name node

Use built-in definitions first. Request syntax context only if needed.
Copy the identifier range's row and byte column into the second request.
The name `refresh` has field `name` under a `function_definition`.
If the inventory is partial, cite only the files examined. An unsupported
kind such as `method` for C has no search result.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"method","name":"refresh","details":true}}
```

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"node_at","language":"python","file":"src/worker.py","row":1,"column":8,"maxTextBytes":32}}
```

## Which headers does a file include?

Use the import kind for an inventory. Here the match is `"cache.h"` at
row 0, including the quotes. An import inventory alone cannot establish
who calls a function. Use `callers` or `callees` for that question.

Python returns the local name. For example, `from pathlib import Path as Target`
gives `Target`. A name and row alone cannot tell you whether the source
used an alias. Report the captured name without guessing.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"definitions","file":"navigation/jobs.cpp","kinds":"import"}}
```

## Distinguish a partial scan from clipped output

For a one-file Python budget under `src`, keep the directory in `scope`.
The totals cover two code lines in `src/task.py` alone. The scan stopped
before `src/worker.py`, so report partial coverage and stop.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"metrics","language":"python","scope":"src","maxFiles":1}}
```

For a one-match function inventory the result shows `dispatch` at
`src/task.py:0`. Report that the match limit omitted further evidence.
Neither result supports an absence claim. Only an empty result or kind
with `absenceSupported: true` establishes absence within the selected
scope, filters and supported syntax.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"definitions","language":"python","scope":"src","kinds":"function","maxMatches":1}}
```

### Find related tests or review a change

Search both implementation and test files. For related tests follow
`evidence.tests[].edgePath` from test to target and cite the caller file
and edge row at every step. In this example `other.clear` is unresolved.
There is no confirmed test path. Leave coverage open.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"tests","file":"navigation/cache.h","target":"Cache::clear","scope":"navigation","depth":2}}
```

For impact, the two paths are `reset` to `Cache::clear` and `main` via
`reset`. Both calls start on row 4 of their respective caller files.
Match changes in input order and flag any that could not be mapped.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"callers","impact":true,"scope":"navigation","changes":[{"file":"navigation/cache.h","target":"Cache::clear","startByte":79}],"depth":2}}
```

## Read one or several implementations

For a known method go straight to the implementation.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"source","file":"src/worker.py","target":"Worker.refresh","kind":"method"}}
```

Read `evidence.source.text` and cite the path and declaration start.
Wait for this reply before choosing a helper mentioned in the body.
When both names are already known, request them together instead.
Copy each project-relative path exactly as supplied. Even from a
subdirectory, `src/task.py` stays `src/task.py` in its item.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"source","items":[{"id":"1","file":"src/worker.py","target":"Worker.refresh"},{"id":"2","file":"src/task.py","target":"dispatch"}]}}
```

Check each ID and status in `evidence.results`. A shortened prefix has
`textTruncated: true` and its own `textRange`. For overloads select a
candidate by signature or declaration start only after resolving ambiguity.

### Combine signatures and implementations

Suppose the user wants the complete API of two files and the code of
two known methods or functions. With MCP connected, make both calls
through `symbol_search` even if the client also lists a CLI executable.
Use the [grouped outline](#what-functions-does-one-module-declare) for
all declarations and the grouped source request above for the two
bodies. Keep the requested order in each array. The requests can run
together when both targets are known. If the user asks for the body of
the first method in the outline, wait for that result before selecting it.

### Find methods without documentation

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"definitions","file":"src/worker.py","kinds":"method","owner":"Worker","prefix":"ref","missingDocs":true}}
```

Filter by the exact owner and local prefix before limiting results. Check for missing documentation only on supported kinds.

### Locate every spelling

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"references","file":"src/worker.py","name":"refresh"}}
```

Cite each range and syntax role. A matching name can belong to a different binding. Use `callers` to trace confirmed calls.

### Explain complexity

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"metrics","file":"src/worker.py","minComplexity":1,"breakdown":true}}
```

Add the base to all decision counts. Apply the inclusive threshold to functions and keep file totals unchanged.

## Orient yourself in a directory

Start with a single map when the question is about the project. Read
`inventory.languages`, the directory ranking and inferred entry points.
The example covers three files. The candidate `main` starts on row 2
in `navigation/start.cpp`. A partial map cannot rule out more languages.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"repository_map","scope":"navigation"}}
```

## Follow an import

When the endpoints are known, go straight to the path. The first import
in `navigation/jobs.cpp` includes `cache.h` at row 0. For direct importers
start at the header and use `direction` set to `reverse` without a destination.
For callers of a function start with `callers` instead.

```json
{"name":"symbol_search","arguments":{"projectRoot":"<root>","operation":"dependencies","file":"navigation/jobs.cpp","scope":"navigation","destination":"navigation/cache.h"}}
```

## More calls in a POSIX shell

Set `project_root` to the absolute editor root in each shell session as in
the [CLI guide](cli-call.md). In PowerShell substitute the tool name and
JSON in the guide's here-string template. Run only the calls needed for
the task.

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

### Run both supplied Python queries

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

### Outline one module

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"outline","language":"python","file":"src/task.py"}
JSON
```

### Outline a class and trace a selected method's callers

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"outline","language":"cpp","file":"navigation/cache.h"}
JSON
```

Wait for the outline. For an overview, stop once the signatures suffice.
For incoming calls use the selected function's `qualifiedName` and
`range.startByte`. Here `Cache::clear` starts at byte 79. The example's
two-file budget deliberately leaves the scan incomplete.

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"callers","language":"cpp","file":"navigation/cache.h","target":"Cache::clear","startByte":79,"depth":1,"scope":["navigation"],"maxFiles":2}
JSON
```

Only `reset` has a resolved edge to `Cache::clear` in these two files.
Report the unresolved `other.clear()` separately and mention the skipped file.

### Limit a caller scan to the root file

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"callers","language":"cpp","file":"navigation/cache.h","scope":["navigation"],"target":"Cache::clear","depth":1,"maxFiles":1}
JSON
```

### Trace direct calls from main

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"callees","language":"cpp","file":"navigation/start.cpp","scope":["navigation"],"target":"main","depth":1}
JSON
```

### Trace two hops from main

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"callees","language":"cpp","file":"navigation/start.cpp","target":"main","depth":2,"scope":["navigation"]}
JSON
```

### Inspect the identifier returned by a method search

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"src","kinds":"method","name":"refresh","details":true}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"node_at","language":"python","file":"src/worker.py","row":1,"column":8,"maxTextBytes":32}
JSON
```

### List included headers

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"definitions","file":"navigation/jobs.cpp","kinds":"import"}
JSON
```

### Limit the scan or the result

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"metrics","language":"python","scope":"src","maxFiles":1}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"definitions","language":"python","scope":"src","kinds":"function","maxMatches":1}
JSON
```

### Test paths and affected files

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"tests","file":"navigation/cache.h","target":"Cache::clear","scope":"navigation","depth":2}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"callers","impact":true,"scope":"navigation","changes":[{"file":"navigation/cache.h","target":"Cache::clear","startByte":79}],"depth":2}
JSON
```

### Read selected declarations

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"source","file":"src/worker.py","target":"Worker.refresh","kind":"method"}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"source","items":[{"id":"1","file":"src/worker.py","target":"Worker.refresh"},{"id":"2","file":"src/task.py","target":"dispatch"}]}
JSON
```

### Inspect declarations and decisions

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"definitions","file":"src/worker.py","kinds":"method","owner":"Worker","prefix":"ref","missingDocs":true}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"references","file":"src/worker.py","name":"refresh"}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"metrics","file":"src/worker.py","minComplexity":1,"breakdown":true}
JSON
```

### Map a directory and trace a header dependency

```sh
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"repository_map","scope":"navigation"}
JSON
"${TREEMCP_EXECUTABLE:-treemcp}" --workspace-root "$project_root" call symbol_search --args - <<'JSON'
{"operation":"dependencies","file":"navigation/jobs.cpp","scope":"navigation","destination":"navigation/cache.h"}
JSON
```

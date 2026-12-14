# Worked TreeMCP calls

Each block shows MCP `tools/call` parameters. In OpenCode call the corresponding
advertised tool with just the `arguments` object. These paths assume the
TreeMCP `tests/fixtures/opencode` directory is the editor project root.
Use your own project's paths and results. For the [CLI equivalents](cli-call.md)
omit the session ID.

When needed, discover grammars with `{"name":"languages","arguments":{}}`.
Before file calls send e.g.
`{"name":"check_workspace","arguments":{"projectRoot":"/home/dev/Проект B"}}`
with the actual absolute editor root. Replace `<id>` with the returned
`workspaceId` only on a confirmed match.

## Where is the Python function defined?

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

## Which functions and classes occur under src?

Share the scope for independent queries. Group the results by ID.
Here `functions` finds `dispatch` and `refresh`, while `classes` finds `Worker`.
If one item fails, keep the other item's evidence and check its flags.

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

## Which method on this unfamiliar class exposes a clear operation, and who calls it?

The header belongs to a C++ project. Start with its outline.

```json
{
  "name": "file_skeleton",
  "arguments": {
    "workspaceId": "<id>",
    "language": "cpp",
    "path": "navigation/cache.h"
  }
}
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
{
  "name": "call_graph",
  "arguments": {
    "workspaceId": "<id>",
    "language": "cpp",
    "path": "navigation/cache.h",
    "qualifiedName": "Cache::clear",
    "startByte": 79,
    "direction": "callers",
    "depth": 1,
    "paths": ["navigation"],
    "maxFiles": 2
  }
}
```

The edge has `caller: 1` and `callee: 0`. Look up those indices in `nodes`
and cite the edge's range. An example answer is

> `reset` calls `Cache::clear` in `navigation/jobs.cpp` at zero-based row 4
> (line 5). The same file has `other.clear()` at row 10 (line 11). Its
> dispatch is unresolved (`dynamic`), so I can't count it as another caller.
> The scan was incomplete and truncated. It read `navigation/cache.h` and
> `navigation/jobs.cpp` but the two-file limit skipped `navigation/start.cpp`.
> There may be more callers.

If complete caller coverage matters, repeat the incoming request with a
sufficient file budget and recheck the flags.

## How can main reach the cache?

Start from the known unique definition of `main`. A two-hop outgoing graph
covers the intermediate call and includes the file skipped above.

```json
{
  "name": "call_graph",
  "arguments": {
    "workspaceId": "<id>",
    "language": "cpp",
    "path": "navigation/start.cpp",
    "qualifiedName": "main",
    "direction": "callees",
    "depth": 2,
    "paths": ["navigation"]
  }
}
```

The edges give `main` → `reset` → `Cache::clear`. The call sites are
`navigation/start.cpp` and `navigation/jobs.cpp`, both at row 4 (line 5).
This describes a syntactic call path. Runtime execution depends on the program.

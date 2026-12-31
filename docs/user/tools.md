# Search tools

Choose the tool by the question you want to answer. In MCP, pass its name and
arguments to `tools/call` and read `structuredContent`. The terminal command
`treemcp --workspace-root /absolute/project call TOOL --args -` takes the same
search arguments with project selection omitted. MCP discovery advertises the
workspace mode's requirements and the active batch limit.

| I want to…                                      | Tool                                                      | Arguments                                                                                           |
| ----------------------------------------------- | --------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Map repositories, trace imports, find declarations, identifier uses, implementations, syntax nodes, file APIs, metrics, calls, related tests or affected files | [symbol_search](../../schemas/symbol_search.json) | `operation` with a file, scope or list of selections. [Examples](#plan-a-search) |
| See which languages and extensions I can search | [languages](../../schemas/languages.json)                 | None                                                                                                |
| [Check or explain a query](#explain-a-query)                  | [query_validate](../../schemas/query_validate.json)       | `language`, `query`. Check `valid` and the diagnostic's UTF-8 byte offset.                          |
| Learn the node types in a snippet or file       | [syntax_tree](../../schemas/syntax_tree.json)             | `language` and either `source` or `path`. Adjust `maxDepth` and `maxNodes` to see more of the tree. |
| Find one syntax pattern                         | [structural_search](../../schemas/structural_search.json) | `language`, `query`, and one of `source`, `path` or `paths`                                         |
| Find several patterns in the same files         | [batch_search](../../schemas/batch_search.json)           | `paths` and a list of queries, each with its own `id`, `language` and `query`                       |
| Check whether MCP serves the editor's project   | [check_workspace](../../schemas/check_workspace.json)     | Absolute `projectRoot` in the server's filesystem. Available over MCP.                             |
| Free a project slot in the session              | [release_workspace](../../schemas/release_workspace.json) | The `workspaceId` returned by `check_workspace`. Available over MCP.                                |

## Plan a search

Use `treemcp search` in a terminal. For example, from a project root run

```sh
treemcp search definitions --language python --scope src --kind function
treemcp search outline --file src/worker.py
treemcp search callers --language cpp --file lib/cache.h --scope lib --target clear --signature "void clear()"
treemcp search callees --file app/main.cpp --scope app --target main --depth 2
```

From a subdirectory put `--workspace-root <absolute-project-root>` before
`search`. Each command opens just that project and exits. No MCP connection
or running server is needed.

For JSON input use `treemcp call symbol_search --args -` and send one object
on stdin. For MCP call `symbol_search` with the same fields **plus**
`projectRoot`, the absolute editor project root in the server's filesystem.
A live search checks it before reading source. No workspace ID or preliminary
call is needed. A CLI example using JSON follows.

```json
{"operation":"definitions","language":"python","scope":"src","kinds":["class","function"],"exclude":["generated/"],"dryRun":true}
```

| Operation | Inputs | Evidence |
| --- | --- | --- |
| `repository_map` | A `scope`, optional `language` | [Static counts, entry point candidates and import rankings](#map-a-repository) in `evidence.inventory`. |
| `dependencies` | A `file` and `scope`, optional `direction`, `depth` and `destination` | [Module paths and import sites](#trace-module-dependencies) in `evidence.modules` and `evidence.imports`. |
| `definitions` | One `file` or a `scope`, optional `kinds`, `name` and `details`. | [Per-kind status and matches](#find-definitions-by-name) in `evidence.items`. |
| `references` | One `file` or a `scope` and an exact `name`. | [Syntactic occurrences and roles](#find-identifier-occurrences) in `evidence.references`. |
| `node_at` | One `file` and a byte position. | [Named node, parents and optional children or text](#inspect-a-syntax-node). |
| `metrics` | One `file` or a `scope`, optional `details` or scoped `totalsOnly`. | [Line counts, declarations and complexity](#measure-source-code) in `evidence.totals`, with file and function breakdowns. |
| `outline` | One `file` or a list of `items` | [Signatures and lexical parents](#outline-a-file) in `evidence.entries` or grouped `evidence.results`. |
| `source` | One `file` and `target`, or a list of `items` | [Declaration text and ranges](#read-a-declaration) in `evidence.source` or grouped `evidence.results`. |
| `callers`, `callees` | Definition `file`, search `scope` and `target` | [Calls](#trace-callers-and-callees) in `evidence.nodes` and `evidence.edges`, plus ambiguous and unresolved sites. |
| `tests` | Same root and scope as `callers` | [Related tests](#find-related-tests), call paths and separate hints. |
| `callers` with `impact` | A single root or ordered `changes`, plus `scope` | [Minimum hops, example paths and affected files](#review-change-impact). |

Maps and dependencies use [mixed-language discovery](#mixed-language-discovery).
For other operations specify `language` for scopes without a root file
and for unknown extensions. Unambiguous files select their grammar.
C++ headers with `.hpp`, `.hh` and `.hxx` extensions need no language flag,
even with a simple target name. For example, use
`treemcp search callers --file lib/cache.hpp --scope lib --target clear`.
A `.h` header requires `c` or `cpp` unless a qualified target such
as `Cache::clear` uniquely identifies C++. An explicit grammar must agree
with the registered extension and any such qualification. The
`languages` tool lists supported operations per grammar.

`scope` accepts a project-relative path or a list of up to 64 paths. Repeat
`--scope` or the definitions option `--kind` for multiple values. For `include` and `exclude`, use
JSON arrays or repeat the corresponding option. Other JSON fields map to
hyphenated options, e.g. `startByte` to `--start-byte`. A dry run
(`--dry-run`) returns `status: planned` and the effective operation,
grammar, filters, strategy, fields and limits. It validates the request
without checking project availability or scanning files. The deadline
also covers filter compilation during a dry run. MCP still requires
an absolute `projectRoot` without `..`. The CLI accepts a relative or absolute
`--workspace-root` and leaves the directory unopened. The normalized
plan can occupy up to 16 KiB. Omit the flag to execute directly.

```json
{"operation":"callers","language":"cpp","file":"lib/cache.h","scope":"lib","target":"clear","signature":"void clear()"}
```

A target can be qualified or a unique local name. Select by a complete
displayed signature or a suffix starting after a space. For example,
`void clear()` matches `static void clear()`. Spelling and internal spacing
matter. For ambiguous names inspect up to eight candidates and choose
a qualified target or a definition's `startByte` instead of a signature.
The graph uses the definition in the same parse. A byte offset checks the
current name and position only. Refresh after edits. The root always
counts against the file budget and is read even if filters exclude it.
Use `"scope":"."` for a project scan or set `scope` to the definition file for a local scan.

Directory scans accept `include` and `exclude`. The default `maxFiles`
is 256, up to 2048. The default `maxMatches` is 100 per kind, up to 200.
The number of selected kinds cannot exceed the configured batch limit. See the
[outline](#outline-a-file) and [graph](#graph-limits) limits. The default deadline
is 30 seconds.

Read `status`, `next` and the evidence before answering. A structured
status also appears for invalid requests and execution failures, so CLI
exit 0 alone does not establish a successful search.

| Status | What the result supports |
| --- | --- |
| `complete` | Cite returned evidence using zero-based rows. For calls use the caller path and edge row. For imports use the source path and spelling row. Keep ambiguous and unresolved sites separate when `unresolvedDispatch` is true. |
| `empty` | No matching syntactic evidence within the requested filters and supported analysis. Only this status sets `absenceSupported` for the result or individual kind. |
| `partial` | Work was incomplete or source syntax was unreliable. Inspect `scanned`, diagnostics and `limitsReached`. More matches may exist. |
| `clipped` | Output was shortened. The independent `clipped` flag can also accompany partial work. |
| `ambiguous`, `stale` | Choose a candidate or refresh the selection. No call edges are inferred. |
| `projectMismatch` | This MCP server serves a different root. No files were searched. Run the CLI for the requested project if authorized. Never switch interfaces after a denial or failed query. |
| `invalid`, `unsupported`, `failed` | Check the diagnostic, correct the request or address the execution problem. |

The plan describes requested scope. `scanned.files` lists parsed files,
with `filesTruncated` if the list itself exceeded the budget. A file
limit can leave a partial scan with no clipped evidence. Check the status
of each item in a mixed result. An empty syntactic graph cannot rule out
runtime callers.

## Map a repository

Use one `repository_map` for an unfamiliar directory or project. Use
`outline` directly when you already know which file's API you need.

```sh
treemcp search repository_map --scope navigation
```

```json
{"operation":"repository_map","scope":["navigation","navigation/jobs.cpp"],"maxEntries":5}
```

`evidence.inventory` describes static source on disk. The sample directory
has three C++ files. The map identifies `main` in `navigation/start.cpp`
and shows an include of `navigation/cache.h` in `navigation/jobs.cpp`.

- `files` counts parsed paths. `declarations` uses the same supported
  declarations as [metrics](#measure-source-code), including nested
  declarations. `languages` gives both counts for every grammar found,
  in ID order.
- `directories` groups files by immediate project-relative parent.
  `.` denotes the root. Larger groups come first.
- `entryPoints` lists functions with bodies named `main` or, in C#,
  `Main`, in scan order then declaration order. Each includes the name
  range and `inferred: true`. Verify a candidate against the application's
  configuration before treating it as the actual startup routine.
- `frequentlyReferenced` ranks destinations by distinct other files
  importing them, highest first. Each has one example import. Both
  directory and module ties use ascending case-sensitive paths.
  `importCount` and `resolvedImportCount` count individual sites,
  including repeats and self-imports.

`maxEntries` limits each of the three ranked lists separately (default
10, range 1–1024). Check `directoryCount`, `entryPointCount` and
`referencedModuleCount` for totals before display limits. A clipped list
keeps these totals. A partial map covers only the work completed. Cite
the scanned scope and first skipped path or diagnostic. A language missing
from a partial map may still be present.

### Mixed-language discovery

Both repository operations require `scope`. They use the same ordered,
read-only [workspace scan](#workspace-files) as other searches. Overlapping
paths select a file once. By default every registered suffix participates.
`.h` selects C++ once. Supply `language` to restrict the entire scan to
that grammar, including `c` for C headers. Files without a supported
suffix and ignored entries stay outside the inventory and file budget.
The starting file and optional destination must have supported suffixes
consistent with the restriction.

The starting file counts first, even outside the scope or its optional
globs. It must pass workspace access and ignore checks. The remaining
files follow the scope and filters. The default budget is 256 eligible
files, up to 2048. A skipped binary source, read or parse problem, syntax
errors, a work limit or a destination outside the parsed set makes the
analysis partial. Each request rebuilds its index from current files.

## Trace module dependencies

Ask for `dependencies` to follow static imports. To find code that actually
invokes a function use [callers](#trace-callers-and-callees).

```sh
treemcp search dependencies --scope navigation --file navigation/jobs.cpp
treemcp search dependencies --scope navigation --file navigation/cache.h --direction reverse
```

```json
{"operation":"dependencies","scope":"navigation","file":"navigation/jobs.cpp","destination":"navigation/cache.h","depth":2}
```

The default `forward` direction follows imports from `file`. `reverse`
finds files importing it. `depth` counts hops from that file (default 1,
maximum 8). `evidence.modules` lists reached files and their minimum hops.
Breadth-first traversal expands each module once. `imports` records each
site in source-to-destination order even during reverse traversal. The
spelling and half-open UTF-8 range belong to the source and include
literal quotes or angle brackets when present. For example, the include
in the example starts at row 0, byte 9.

With `destination`, traversal stops at the first shortest path.
`pathFound` reports success and `edgePath` gives zero-based indices into
`imports` in traversal order. Only resolved imports participate. Reverse
traversal lists only confirmed importers.
`file` equal to `destination` gives a zero-hop path. Other visited sites
may also appear. A false result only describes the traversal performed.
Check depth, coverage and clipping before drawing conclusions.

- `resolved` means a unique match among scanned modules. `ambiguous`
  means more than one file supplied a matching key. `unresolved` covers
  missing local paths or unsupported indirect forms. `external` marks
  a package or system spelling without a local match under these rules.
  It does not verify the package exists. A restricted or incomplete scan
  can hide a competing match.
- A `reexport` supplies a module edge. `typeOnly` marks an entirely
  type-only script clause. `sideEffect` identifies bare script imports
  and Go blank imports. All participate in static counts, including
  unused imports. They cannot establish runtime execution.
- `maxNodes` (128 by default, up to 512) includes the starting file.
  `maxEdges` (256 by default, up to 1024) includes unresolvable sites.
  Lists share a 160 KiB evidence budget. An 8 MiB index budget bounds
  retained keys and sites. Spelling over 4096 bytes makes the scan partial.

### Static module rules

| Grammar | Evidence and matching |
| --- | --- |
| JavaScript, TypeScript, TSX | Static imports and re-exports with a source literal. Relative paths use exact registered script suffixes or a unique matching stem across selected script files. Bare packages stay external. |
| Python | Dotted imports, including aliases and relative `from` statements. Match paths from the project root or the importing directory, treating `__init__` as its package. Relative imports can reach the project root. Going above it leaves the import unresolved. A relative dot alone selects named submodules. If a named origin has no file, try each imported name as a submodule. |
| C, C++ | Quoted includes relative to the including file. Angle brackets indicate system headers. Macro includes stay unresolved. |
| Ruby, Zig | Literal `require_relative` (optional `.rb`) and relative `@import` of `.zig` files. Other literal requires and package imports stay external. |
| Go, Haskell | A Go path selects a project-relative directory, with multiple files ambiguous. Haskell uses declared module names before any alias. |
| Java, Kotlin, C#, PHP | Package or namespace names and qualified declarations. Java, Kotlin and C# lookup ignores whitespace and comments between dotted name components while preserving the original import spelling and range. Aliases retain the imported target spelling. PHP resolves a leading backslash from the global namespace and applies a grouped prefix to each clause. PHP type, namespace and function lookup ignores ASCII case. Constant imports stay external. Multiple providers remain ambiguous. |
| Rust | File-backed `mod` and simple local `use` paths. Both `sub.rs` and `sub/mod.rs` look under `sub/` for children. `self::` starts in the current module, each `super::` climbs one declared parent and `crate::` starts at the inferred crate root. Include the declaring `mod` chain through `lib.rs` or `main.rs` in scope. A standalone file declaring sibling modules can also serve as a root. For `use crate::a::b::f`, TreeMCP follows declared modules through `b` and treats a final non-module name as an item in that file. A missing intermediate module leaves the path unresolved. |
| Swift | Import paths are external module names. A file name alone cannot identify a Swift build target. |

TreeMCP reads syntax only. It never invokes Git, builds, package managers
or network resolvers. Dynamic loading, compiler search paths, package
manifests and build configuration are outside this analysis.

## Measure source code

```sh
treemcp search metrics --file src/worker.py --details
treemcp search metrics --file src/worker.py --min-complexity 1 --min-lines 2 --breakdown
treemcp search metrics --scope src --language python --totals-only
treemcp search metrics --language python --scope src --exclude 'src/generated/**' --max-files 50
```

For MCP use `symbol_search` with the project root. For CLI JSON omit `projectRoot`.

```json
{"projectRoot":"/work/app","operation":"metrics","language":"python","scope":"src","details":true,"maxEntries":100}
```

Read `evidence.totals` for the whole selection. By default a scope also
returns `evidence.files` in scan order. Use `totalsOnly: true` or
`--totals-only` for combined counts. This option requires a scope and
excludes function details. It skips the per-file result list and its
`fileBytes` limit. The same files contribute to totals and `scanned`.
File limits and parser diagnostics can still make totals partial.
Overlapping paths count once.

For a review request `details` to list functions with path, qualified name, declaration
range, physical `lines`, `complexity` and `maxNesting`. Start with functions
that combine deep nesting and many decisions. Use the ranges to inspect
them before recommending changes.

Use `minLines`, `minComplexity` and `minNesting` separately or together.
Each threshold is inclusive. Functions must meet all supplied minimums.
For example, `--min-complexity 5 --min-nesting 2` keeps functions scoring
at least five with controls nested at least two levels deep. The scan
keeps declaration order, including ties. Thresholds run before `maxEntries`
and the function byte limit. The per-file counts and totals include every
scanned function, even if the detail list is empty or clipped.

Add `breakdown: true` to explain each score. The function's `breakdown`
contains `base` (one) and `decisions`, a map from Tree-sitter node type
to positive count. One `if_statement` and two `for_statement` nodes give
a score of four. Nested callables have their own scores. Without this
flag the map is omitted. Thresholds and breakdown enable `details` and
conflict with explicit `details: false` or `totalsOnly: true`.

- `totalLines` is the sum of `blankLines`, `codeLines` and `commentLines`.
  LF ends a line, including CRLF. Count a final unterminated line once.
  An empty file has zero lines. Space, tab, CR, vertical tab and form feed
  are whitespace. A lone CR does not split a line.
- A non-whitespace byte outside a grammar comment makes the line code,
  including a line with a trailing comment. Remaining lines touched by a
  comment count as comment-only, including empty lines inside block
  comments. Other lines are blank. Comment delimiters inside strings and
  Python docstrings count as code.
- `declarations` counts named [outline declarations](#outline-a-file) before
  display limits. `functions` counts those with function bodies, including
  supported methods and nested functions. A function spans the rows touched
  by its declaration, including wrappers and nested bodies. Nested spans
  can overlap. File line counts always count each row once.
- `longestFunctionLines`, `maxComplexity` and `maxNesting` are maxima over
  functions. They are absent when there are no measured functions. Zero
  nesting means a measured body has no counted decisions.
- `errorNodes` and `missingNodes` count parser recovery nodes. Syntax errors,
  errors reading eligible files or exhausted traversal limits make the result `partial`.
  Treat counts from recovered trees as provisional. For example, the C++
  grammar can insert missing nodes at valid `= {}` defaults. `analysis` in
  `limitsReached` indicates incomplete declaration extraction or a walk
  beyond 256 syntax levels. An empty scope gives `empty`. An empty file
  gives `complete` with zero counts.

Complexity starts at one per function. Add one per decision node in the
body, skipping nested callables. Nesting counts the most decision nodes on
one syntax path. An `else if` represented as a nested `if` increases depth.
Boolean operators, plain `else`, early returns and unlisted nodes add
nothing. This syntactic score cannot measure runtime paths or cognitive
complexity. There is no metric selector. Unsupported options are rejected.

| Grammar | Decision node types |
| --- | --- |
| Python | `if_statement`, `elif_clause`, `for_statement`, `while_statement`, `conditional_expression`, `except_clause`, `case_clause` |
| C | `if_statement`, `for_statement`, `while_statement`, `do_statement`, `conditional_expression`, `case_statement` (including default) |
| C++ | C nodes plus `for_range_loop` and `catch_clause` |
| Rust | `if_expression`, `for_expression`, `while_expression`, `loop_expression`, `match_arm` |
| JavaScript, TypeScript, TSX | `if_statement`, `for_statement`, `for_in_statement`, `while_statement`, `do_statement`, `ternary_expression`, `catch_clause`, `switch_case` |
| Go | `if_statement`, `for_statement`, `expression_case`, `type_case` |
| Java | `if_statement`, `for_statement`, `enhanced_for_statement`, `while_statement`, `do_statement`, `ternary_expression`, `catch_clause`, `switch_label` (including default) |
| Ruby | `if`, `unless`, `elsif`, `while`, `until`, `for`, `when`, `rescue`, `conditional` and the modifier forms of if, unless, while, until and rescue |
| Kotlin | `if_expression`, `when_entry`, `for_statement`, `while_statement`, `do_while_statement`, `catch_block` |
| Swift | `if_statement`, `guard_statement`, `for_statement`, `while_statement`, `repeat_while_statement`, `ternary_expression`, `switch_entry`, `catch_block` |
| PHP | `if_statement`, `else_if_clause`, `for_statement`, `foreach_statement`, `while_statement`, `do_statement`, `conditional_expression`, `case_statement`, `match_conditional_expression`, `catch_clause` |
| Haskell | `conditional`, `alternative` and each `guards` group. Consecutive equations share one starting point of complexity. |
| Zig | Statement and expression forms of if, for and while, `switch_case` and `catch_expression`. Plain `try` adds nothing. |
| C# | `if_statement`, `for_statement`, `foreach_statement`, `while_statement`, `do_statement`, `conditional_expression`, `switch_section`, `switch_expression_arm`, `catch_clause` |

With `details`, `maxEntries` limits functions across all files (default 256,
range 1–1,024). File and function lists have separate 64 and 96 KiB limits
(`fileBytes` and `functionBytes`). Clipping shortens the lists only.
A `partial` status takes priority over `clipped`. Check both before drawing
conclusions about the whole scope.

## Find definitions by name

```sh
treemcp search definitions --language cpp --scope lib --kind method --name clear --details
treemcp search definitions --file src/worker.py --kind variable --kind import
treemcp search definitions --file src/worker.py --kind method --owner Worker --prefix ref
treemcp search definitions --file src/worker.py --kind method --qualified-name Worker.refresh
```

`name` compares the entire local spelling, case sensitively, before applying
display limits. It is literal data, with no pattern syntax or normalization.
Use `prefix` instead of `name` to match the start of a local spelling.
Both work for every supported kind, including punctuation in imports
and operators. To list an owner's immediate declarations use `owner`
alone or combine it with `name` or `prefix`. Supply the entire owner
as shown in an outline. For example, `A::Box` excludes `B::Box` and
`A::Box::Inner`. For an exact full name use `qualifiedName` alone.
All filters are literal and case sensitive. Duplicate owners and
overloads keep separate matches. Use `details` to compare signatures.

Owner and full-name filters follow outline qualification, using `::`
for C, C++ and Rust and `.` elsewhere. They include `qualifiedName`
on each hit. They apply to functions, methods, classes and types where
supported, except Python type aliases. An incompatible selection,
including a mixed request with variables or imports, returns
`unsupported` before the scan. The same restrictions apply to
[missing documentation](#inspect-documentation).

Omit `kinds` for `function` plus `class` where
available. With `--max-batch-queries 1`, select a single kind explicitly
when both would apply and make a second request if you need the other kind.
Function results include methods. To restrict the result
to methods, use `method`. Selecting both deliberately lists a method twice,
once per kind. Use an outline for supported prototypes without bodies,
including C++ `= default` and `= delete` declarations. C++ function
definitions include constructors with a function-try-block. Conversion
operator names include pointers and references, e.g. `operator int&`.

The `languages` result lists `definitionKinds` in output order for each
grammar. Both discovery and normalized plans identify `templateVersion: 1`.
A known kind unavailable in the selected grammar returns `unsupported`
before any scan. Use a custom pattern for other syntax.

| Language | Class, function and method | Type | Variable | Import spelling |
| --- | --- | --- | --- | --- |
| Python | Classes and named functions including async and nested definitions. Methods have a class parent. | Simple `type X = …` aliases | Identifier on the left of an assignment | Imported dotted name or local alias, including names from a `from` statement |
| C | Function definitions only | Structs, unions, enums and typedefs | Variables and fields outside function bodies | Include operand |
| C++ | Classes and function definitions. Methods include in-class definitions and explicitly qualified definitions. A namespace-qualified free function can also match. | C kinds and `using` aliases | Same as C | Include operand |
| Rust | Functions and methods in implementations or traits | Structs, unions, enums, traits and type items | Simple `let`, `const` and `static` names | Whole `use` argument |
| JavaScript | Classes, functions, generators, variable-bound arrows, functions and generators, class methods | Unsupported | Simple variable declarators, including function bindings | Static import source |
| TypeScript, TSX | JavaScript forms, including declarations inside namespaces and ambient classes | Interfaces, aliases and enums, including ambient declarations | Same as JavaScript | Static import source |
| Go | Functions and receiver methods | Type declarations and aliases | `var`, `const` and simple short declaration names | Import path |
| Java | Classes, records, constructors (including compact record constructors) and methods with bodies in classes, interfaces, enums and enum constants | Interfaces and enums | Field and local declarators | Identifier or dotted path before any wildcard |
| Ruby | Classes, instance and singleton methods including empty methods, predicates and setters | Unsupported | Simple assignments including instance variables and constants | Quoted literal in a bare `require` or `require_relative` |
| Kotlin | Classes, objects, companion objects, functions, extensions and secondary constructors with bodies | Interfaces, enums and type aliases | Simple variable declarations and constructor properties | Alias or dotted import path |
| Swift | Classes, functions, extension members and initializers | Structs, protocols, enums and aliases | Simple bound identifiers | Import path |
| PHP | Classes, named functions and methods with bodies | Traits, interfaces and enums | Simple assignments and properties including `$` | Alias or clause name for each namespace import, including grouped imports |
| Haskell | Function equations, including local definitions and operators. No class or method filter | Data, newtype, type synonym and class declarations | Named value bindings | Alias or module name |
| Zig | Functions and container methods. No class filter | Named struct, union, enum and opaque containers | Other simple variable declarations | Quoted path in `@import` |
| C# | Classes, records, constructors, local functions, methods and accessors with bodies | Structs, interfaces and enums | Variable declarators and property names | Alias or namespace/type in a using directive |

For Python, `from __future__ import annotations` yields `annotations` and
`from pkg import Item as Local` yields `Local`. A wildcard import supplies
no individual names. For TypeScript and TSX, an import used only for types
still contributes its module path.

Keep quotes or angle brackets when filtering literal import paths. These
are syntactic matches. No package resolution, destructuring expansion,
access checks or type inference takes place.

Each hit has a `path`, `name` and `range` for the spelling. With
`details: true`, declarations from the [outline extractor](#outline-a-file)
also include `qualifiedName`, `signature`, `signatureTruncated` and
`declarationRange`. Use `declarationRange.startByte` for a graph root,
and `range.startByte` to inspect the name. Python type aliases and the
query-based import and variable searches in Python, JavaScript, TypeScript,
TSX, Go, Java and Rust use spelling captures only, as do C and C++ includes.
For Ruby, Kotlin, Swift, PHP, Haskell, Zig and C#, import and variable details identify the
binding and omit its initializer. Signatures use
the outline byte limits. Name captures can be shortened at 1,024 bytes
(`nameTruncated`, limit `nameBytes`). Later names can still appear. If a
declaration or qualified name cannot be extracted, check `analysis` in
`limitsReached` and the file diagnostic. These cases do not support absence
claims.

Paths follow sorted depth-first traversal, then declaration or query cursor
order within each kind. Kinds share one read and parse per eligible file
and 160 KiB of result entries. `scanned.filesRead` counts source buffers
received and `treeBuilds` counts successful parses. Per-kind limits and
completion flags still apply when the overall result is partial or clipped.
After every kind has overflowed its result budget, the scan stops.
`scanned` and diagnostics cover only the visited prefix. Returning exactly
`maxMatches` entries leaves the group open until the next match or the end
of the scan. Metrics continue to count files even when details are clipped.

### Use the same coordinates across searches

Request `explicitRanges: true` or `--explicit-ranges` on `definitions`
or `outline` to replace `range` with the available named ranges.
Use `nameRange.startByte` with `node_at`. Use `declarationRange.startByte`
with the target name for `callers` or `callees`. A decorator or template
can start before the name. For declarations this option enables the
outline extractor even when signatures are omitted. Spelling-only
matches such as imports have only `nameRange`. Anonymous outline entries
have only `declarationRange`. Without the option, `range` still denotes
the spelling in definitions and the declaration in outlines.

## Find identifier occurrences

```sh
treemcp search references --file src/worker.py --name refresh
treemcp search references --language python --scope src --name refresh
```

Choose `references` to locate an exact, case-sensitive identifier in one
file or a scope. Use the spelling in the source, including the sigil
for PHP variables. All sixteen grammars use syntax nodes. Comment text
and literal string contents contribute no identifiers. Embedded code
such as a Python f-string expression can contribute matches.

Each `evidence.references` entry gives `path`, `name`, the spelling's
UTF-8 byte `range` and, where available, the innermost enclosing
declaration's qualified name in `enclosing`. A declaration name belongs
to its surrounding scope. The `role` describes the syntax at the site.

| Role | Typical site |
| --- | --- |
| `definition` | A declaration name, simple parameter or binding |
| `import` | A name or alias in an import, use or using directive |
| `call` | A directly invoked name, including a called member |
| `member` | A selected member or qualified component |
| `value` | Other identifier positions, including arguments and receivers |

Every row has `resolution: "nameOnly"`. Shadowed bindings and unrelated
homonyms remain separate hits. An alias has its own spelling. A call role
identifies syntax only. Use [callers](#trace-callers-and-callees) for
confirmed incoming edges. Roles are best effort for destructuring,
operators, implicit calls and indirect dispatch. Quoted module paths
are available through `definitions` with kind `import`.

Results follow file traversal then source order. `maxMatches` defaults
to 100 and caps the whole list at up to 200 matches or 160 KiB. A further
match signals clipping. A depth limit of 256 or a parse or traversal
failure gives partial coverage. Only a complete empty search supports
absence of the spelling in the searched syntax.

## Inspect documentation

```sh
treemcp search outline --file src/worker.py --documentation --max-doc-bytes 128
treemcp search definitions --file src/worker.py --kind method --missing-docs
```

Use `documentation: true` with `outline` (including groups) or
`definitions`. The optional `documentation` object records `status`.
For `present`, `range` identifies the attached text, `summary` is its
original source prefix with markers or quotes, and `summaryRange` and
`summaryTruncated` describe that prefix. `maxDocBytes` takes 1 to 2,048
bytes, default 256, and requires documentation. Truncation preserves
UTF-8 characters and CRLF pairs and reports the `maxDocBytes` limit.
Ordinary searches omit this evidence.

Use `missingDocs: true` to return only `missing` entries before display
limits. It enables documentation, excludes summaries and cannot take
`maxDocBytes`. In a filtered outline a suppressed parent leaves a null
parent index. Check `qualifiedName` for the full scope. Definition
searches report `unsupported` documentation for variable and import
bindings and Python type aliases. Selecting these kinds with
`missingDocs` rejects the request. Syntax errors make supported
attachments `incomplete` throughout that file. Check the overall scan
status before drawing conclusions about missing documentation.

| Grammar | Attachment rule |
| --- | --- |
| Python | The first statement in the class or function body must be a single string literal. Comments and decorators may precede it. Parentheses and raw strings work. Bytes, f-strings, t-strings, concatenations and later literals do not qualify. |
| C, C++ | Leading `///`, `//!`, `/**` or `/*!`, including before a template header or a single `extern "C"` declaration. Trailing `<` forms are excluded. |
| Rust | Outer `///`, `/**` or a leading `#[doc = "Summary"]` attribute. Other outer attributes may intervene. |
| JavaScript, TypeScript, TSX | A leading `/**` block before the declaration, export or decorators. |
| Java, Kotlin, PHP | A leading `/**` block before the declaration and its annotations or attributes. |
| Go | A leading `//` group or `/*` block. In grouped type declarations a type's own comment takes precedence over the group comment. A `//go:` directive is excluded. |
| Ruby | Leading `#` lines, excluding a shebang. |
| Swift, C# | Leading `///` or `/**` before attributes. |
| Haskell | A leading Haddock `-- |` or `{-|` comment, including before a matching simple signature. |
| Zig | Leading `///` lines. |

Leading comments start on their own line after optional indentation.
A blank line or an unrelated statement breaks attachment. Consecutive
recognized line comments form one range. These rules detect the presence
of documentation syntax and make no judgment about its content.

## Read a declaration

For a known implementation, request it directly. Use [outline](#outline-a-file)
for signatures and [node_at](#inspect-a-syntax-node) for syntax at a position.

```sh
treemcp search source --file src/worker.py --target Worker.refresh --kind method
```

For MCP add the absolute `projectRoot`. For CLI JSON pass the object to
`treemcp call symbol_search --args -` on standard input.

```json
{"operation":"source","file":"src/worker.py","target":"Worker.refresh","maxTextBytes":4096}
```

Use a local or qualified `target` and optionally one `kind` from the
grammar's [definition kinds](#find-definitions-by-name). Matching is
case-sensitive. A function includes methods. The returned kind identifies
methods explicitly. A script arrow bound to a variable counts once and
can also be selected as a variable. Use the import spelling including any
quotes. For a binding with no displayed header, the spelling serves as
its signature. Prototypes without an implementation remain in the outline.

For overloads use the displayed `signature` or a suffix beginning after
a space, or pass the declaration's `startByte`. Supply just one of these
two selectors. Both the outline start and the start of the complete
source declaration work when a wrapper extends the range. The name
and offset check the current parse. They cannot detect a replacement
with the same name at the same offset.

An `ambiguous` result supplies at most eight `candidates` with signatures
and declaration starts. Choose a candidate before retrying. A missing
target or an outdated selector returns `stale`. A syntax error, incomplete
extraction or a signature comparison requiring more than 2,048 UTF-8
bytes returns `partial`. These statuses withhold the body. None establishes
absence. The spelling queries retain up to 4,096 matching bindings per
file and grammar. A selector with omitted bindings is also partial.

Read `evidence.source.path`, `qualifiedName`, `kind` and `text`. The full
`declarationRange` and returned `textRange` use zero-based UTF-8 byte
coordinates with exclusive ends. Text begins at the first token and
preserves whitespace and line endings within the slice. It includes
attached decorators, attributes, templates, export wrappers and the
body. A shared declaration such as `int a, b;` can include other
bindings in the same statement. Consecutive Haskell equations share
one range. Only syntax attached to the declaration is included.

`maxTextBytes` or `--max-text-bytes` sets a per-selection limit from
1 to 32,768 bytes, default 4,096. A prefix ends before a split UTF-8
character or CRLF pair. Check `textTruncated`, `clipped` and
`limitsReached` before quoting an implementation as complete.

### Read independent declarations together

```sh
treemcp search source --item '{"id":"one","file":"src/worker.py","target":"Worker.refresh"}' --item '{"id":"two","file":"src/task.py","target":"dispatch"}'
```

```json
{"operation":"source","items":[{"id":"one","file":"src/worker.py","target":"Worker.refresh"},{"id":"two","file":"src/task.py","target":"dispatch"}]}
```

Use the same 1–16 unique IDs and [file and grammar rules](#outline-several-files)
as a grouped outline. Each item requires `id`, `file` and `target`. Set
`language`, `kind`, `signature` or `startByte` inside that item. Omit all
single-selection fields at the top level. Only `maxTextBytes`, `deadlineMs`,
`dryRun` and the MCP project root apply to the whole group.
Every item uses the editor project root. Keep each path unchanged when
calling from a subdirectory.

The server checks all selectors before reading anything. Read each
`evidence.results` row in input order by ID. A successful row contains
`source`. Check its own status, candidates and clipping. A stale,
ambiguous, failed or partial row makes the group partial and leaves
other rows usable. Each file is read once and each grammar parses it
once. The shared 192 KiB budget charges serialized rows in the same
file and grammar order as grouped outlines. The first row that cannot
fit and all remaining work report `skipped` with `outputBytes`.

If a second selection depends on the first implementation, wait for the
first answer before requesting it. Use [batch search](#batch-search)
for independent Tree-sitter patterns over shared paths.

## Inspect a syntax node

```sh
treemcp search node_at --language python --file src/worker.py --row 1 --column 8 --max-text-bytes 32
```

For MCP add the absolute `projectRoot` to the following JSON. Pass either
a previous result's `startByte` or a zero-based row and UTF-8 byte column. LF starts the next row after its byte. CR counts as
a byte. A column past the LF, a position past EOF or a UTF-8 continuation
byte returns `invalid`. A dry run checks argument shape and startup limits.
Only a live lookup can check the file's byte boundaries.

```json
{"operation":"node_at","language":"python","file":"src/worker.py","row":1,"column":8,"maxTextBytes":32}
```

In the OpenCode fixture, `evidence.node` has type `identifier`, field
`name` and text `refresh`. The nearest named parent in `ancestors[0]`
is a `function_definition`. Selection uses the deepest named node whose
half-open range contains the byte. Anonymous punctuation and gaps select
their named container. EOF, an empty file and positions outside the root
range yield empty evidence. Zero-width missing tokens cannot be selected.

| Option | Default | Range and effect |
| --- | ---: | --- |
| `maxAncestors` | 8 | 0–32 named parents, nearest first |
| `maxChildren` | 0 | 0–64 direct named children in source order, skipping missing tokens |
| `maxTextBytes` | 0 | 0–4,096 bytes from the selected node only, rounded down to a UTF-8 boundary |

Zero disables child or text output. A shortened ancestor chain, requested
child list or text sets `clipped` and identifies the limit. Check
`textTruncated` when text is requested. Syntax recovery anywhere in the
file sets `hasSyntaxErrors` and `partial`. A descent beyond 512 levels
returns `partial` with `syntaxDepth` and no guessed node.

## Search a project

For custom queries or syntax trees on files, send the editor's absolute `projectRoot` to
`check_workspace`. When it returns `{"matches":true,"workspaceId":"…"}`, add
`workspaceId` to the top-level arguments of `syntax_tree` with `path`,
`structural_search` with `path` or `paths`, and `batch_search`. A batch uses one
ID for the entire request. The ID is required in `multi-project` mode and
optional in the default `project` mode. Inline `source` calls, `languages` and
`query_validate` take no ID.

The session can hold 64 projects. When you finish using one, call
`release_workspace` with its `workspaceId`. A successful release returns
`{"released":true}`. Searches already admitted keep their handles. Later uses
of the ID, including a second release, return `invalid_workspace_id`. Check
the same project again to get a fresh ID. On Windows, release the ID and wait
for pending requests before renaming or deleting a selected subdirectory.
The startup root stays open until the session ends.

In `project` mode, a custom query without `workspaceId` searches the directory
opened at startup. On POSIX this can be the original tree even after a rename
and replacement. Pass the ID to detect stale paths. Restart the server to
select a replacement startup root.

`{"matches":false}` means the server does not serve that project. A malformed
root, blocked path or failed check returns a tool error. When you use the CLI,
pass the editor's project root and retain the same relative search arguments.
`paths: ["."]` covers the whole selected project even when the terminal is in
a subdirectory. Use `paths: ["modules"]` for that directory alone.

To find Python function names, pass these arguments to `structural_search`.
Add the confirmed ID for MCP. The capture `@name` returns the identifier and
its location.

```json
{
  "language": "python",
  "query": "(function_definition name: (identifier) @name)",
  "paths": ["."],
  "include": ["src/**/*.py", "tests/**/*.py"],
  "exclude": ["**/generated/"]
}
```

To keep only functions named `answer`, use
`((function_definition name: (identifier) @name) (#eq? @name "answer"))`.
Predicates on a pattern must all pass. Comparisons use the full capture text.

| Predicate                            | Meaning                                                                                  |
| ------------------------------------ | ---------------------------------------------------------------------------------------- |
| `#eq?`, `#not-eq?` with a literal    | Every occurrence of the capture must equal or differ from the string, respectively.      |
| `#eq?`, `#not-eq?` with two captures | Compare occurrences pairwise in capture order. Both sequences must have the same length. |
| `#any-of?`                           | Every occurrence must equal one of the supplied strings. Supply at least one.            |

Reference captures from the same pattern. An absent optional capture has zero
occurrences. Use `query_validate` for syntax and predicate diagnostics.
Other predicates (including `#match?`) and directives are unsupported.

## Explain a query

Use `query_validate` with only `language` and `query` for validity and
pattern count or the first error and its zero-based UTF-8 byte offset.
Set `explain` to inspect the compiled patterns. Neither mode accepts
source, a file or a workspace ID. Neither runs a search.

```sh
treemcp call query_validate --args '{"language":"python","query":"(_) @item","explain":true}'
```

With `explain: true`, a valid query adds `explanation` with the distinct `captureCount`,
`supportedPredicates` and `patterns` in source order. Each pattern reports
its UTF-8 `startByte`, capture names without `@`, quantifiers (`one`,
`optional`, `zeroOrMore`, `oneOrMore`), predicate names in use and
heuristic warnings. The example captures each named node as `item`.

| Warning | What to check |
| --- | --- |
| `leadingWildcard` | The first node after grouping is `(_)` (named nodes) or `_` (also anonymous tokens). A more specific type may reduce matches. |
| `multipleRoots` | Tree-sitter reports a pattern without a single fixed root. Check sibling sequences and repetition. |
| `repeatedCapture` | A capture may occur more than once per match. Check how much text each result can include. |

Warnings cannot predict cost on a particular file. They never invalidate
a query. Both modes enforce the predicate rules above. Invalid queries return the same diagnostic without an explanation.
Check `explanation.truncated` for omitted metadata. The response includes
up to 64 patterns within 64 KiB of pattern entries and up to 64 captures
and 64 predicate names per pattern. Overall pattern and capture counts
remain exact.

## Workspace files

Use the exact spelling on disk and forward slashes relative to the workspace
root. A case mismatch counts as a missing path, including on case-insensitive
volumes. Use `.` alone to select the root. Absolute paths, empty components, inner
`.` or `..`, backslashes, device names and alternate data streams are rejected.
The same component rules apply on POSIX and Windows. Recursive searches skip
names ending in a dot or space, names longer than 255 UTF-16 units, and names
containing control characters U+0000–U+001F or any of `\ / : " * ? < > |`.
Reserved device names such as `NUL.py` are skipped even with an extension.
When a recursive scan encounters a visible file or directory with an unsupported
name (including invalid UTF-8 on POSIX), it reports the parent directory once
and marks the search incomplete. Other eligible entries are still searched.
On Linux, reading workspace files requires the system procfs at `/proc/self/fd`.

| Input    | Files searched                                                                                                                                                                                                                                                                  |
| -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `source` | Inline UTF-8 text in the supplied language.                                                                                                                                                                                                                                     |
| `path`   | One regular file, using your explicit grammar regardless of extension. A rejected read is a tool error.                                                                                                                                                                         |
| `paths`  | Files or directories, recursively. Overlapping paths count once. Extensions come from `languages` and are case-sensitive. `cpp` selects `.C`, `c` selects `.c`, and both select `.h`. Use `javascript` for `.jsx`, `typescript` for `.ts`, `.cts`, `.mts`, or `tsx` for `.tsx`. |

### Directory exclusions

Scoped searches skip `docs`, `cmake`, `build`, `target`, `venv`, `node_modules`,
`CMakeFiles`, `dist`, `coverage` and `__pycache__` by default. Directory names
match exactly and case-sensitively on every platform, at any depth. The
exclusions apply even when `paths` names an excluded directory or a file
inside it. A single-file `path` can open a file inside an excluded directory
when the other workspace rules allow it.

| Startup option | Effect |
| --- | --- |
| `--ignore-dir NAME` | Replace the entire default set with the supplied names. Repeatable. |
| `--add-ignore-dir NAME` | Add a name to the set. Repeatable. |
| `--remove-ignore-dir NAME` | Remove a name from the set if present. Repeatable. |
| `--no-default-ignore` | Start with an empty set unless `--ignore-dir` supplies a replacement. |

Pass one directory name per option. Commas are literal characters, and names
follow the workspace component rules above. On POSIX, encode names in UTF-8.
TreeMCP validates every name, even one that a later removal would cancel.
An invalid name prints a diagnostic to stderr and exits with code 2.

TreeMCP starts with the default or empty set, applies any replacement, then
applies additions and finally removals. Argument order and duplicate names
have no effect on the result. Removing an absent name does nothing.

For example, start the stdio server with either command below.

```sh
# Allow docs and cmake while keeping the other defaults
treemcp --remove-ignore-dir docs --remove-ignore-dir cmake
# Allow docs and skip vendor in addition to the remaining defaults
treemcp --remove-ignore-dir docs --add-ignore-dir vendor
```

The set is configured once per process and applies to stdio and CLI `call`.
A `multi-project` server uses one set for every selected project and checks
the same names in project paths under the shared root. All other filters and
workspace boundary checks still apply when the set is empty or a name is
removed. Ignore-file negation applies only to ignore-file rules.

### Globs and ignore files

**Filters.** With `paths`, `include` selects files and `exclude` skips files
or directories. Globs are case-sensitive. A bare name matches anywhere, a
leading or internal slash anchors the pattern at the root, and a trailing slash
selects directories in `exclude`. A trailing slash in `include` is an error.
Use `src/**` to include files beneath the root's `src` directory.
Within one component use `*`, `?` or bracket classes.
A whole `**` spans directory levels, so `src/**/*.py` also finds `src/main.py`.

**Ignore files.** Both `path` and `paths` honor each directory's `.gitignore`
then `.ignore`, from the root down, including for tracked files. The last
matching rule wins. A leading `!` can restore a file while its parent remains
searchable. Patterns use Git syntax and match UTF-8 bytes case-sensitively.
An unreadable or invalid ignore file skips its subtree and gives a diagnostic.
Scoped searches (`scope` or `paths`) skip hidden entries, symbolic links,
reparse points, special files, files containing NUL and invalid UTF-8.
These exclusions alone leave the search complete. An empty result supports
absence only among eligible sources. Binary files can still consume a file
slot because the scanner checks their contents after selection. A single
`path` returns a tool error for excluded files. An explicit `file`, including
a call graph root, returns `failed` for NUL or invalid UTF-8 and identifies
the reason in `message`.
Source and ignore files may contain other control characters such as ESC.
Regular files with hard links remain eligible.
During enumeration, an entry observed as an excluded type can be skipped even
if it is replaced concurrently. [Workspace boundary](https://github.com/sigdev2/treemcp/blob/main/docs/development/security.md)

## Read a search result

Ranges use zero-based rows and **UTF-8 byte** columns. The end is exclusive.
Add one to the row for an editor line number. Each range refers to the contents
read from that file. Files in the same search can reflect edits made at different times.

Scoped single searches return
matches in file discovery order, which can vary by filesystem. Each file's
matches follow query cursor order. When a scoped single search reaches its match
or byte limit, its flags reflect the scan through the first match that does not
fit, including the cursor state at that point.

A pattern without captures returns one entry per match with an empty
`captures` array. Add a named capture such as `(decorator) @decorator` to
get the source range and text for navigation.

| Field                      | How to use it                                                                                                                                                                                          |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `truncated`                | A display limit omitted nodes, matches, captures or text. Narrow the scope or adjust the relevant limit. `capturesTruncated` and `textTruncated` locate clipping. Ranges still cover the full capture. |
| `incomplete`               | Some work could not finish. Check diagnostics for file or traversal problems, and simplify a query that exhausts cursor capacity.                                                                      |
| `hasSyntaxErrors`          | The parser recovered from errors in the source. Inspect the affected locations before relying on them.                                                                                                 |
| `deadlineExceeded` (batch) | Only part of the scope may have been examined. Narrow the scope or increase `deadlineMs`.                                                                                                              |

An empty match list with both `truncated` and `incomplete` false means the search
finished with no matches in eligible inputs. For a batch, check each item's flags and error.

## Grammar selection

Use `treemcp call languages` or MCP `languages` to check the installed
IDs, case-sensitive extensions, operations and definition kinds. For a
file with one matching grammar, built-in searches infer the ID.
Maps and dependencies allow [mixed grammars](#mixed-language-discovery).
Other searches require the ID for a directory alone, an unfamiliar suffix
or an ambiguous header. Custom queries always take a grammar.

| ID | Extensions | Example |
| --- | --- | --- |
| `ruby` | `.rb` | `treemcp search definitions --file lib/box.rb --kind method --name 'ready?'` |
| `kotlin` | `.kt`, `.kts` | `treemcp search metrics --language kotlin --scope src --details` |
| `swift` | `.swift` | `treemcp search outline --file Sources/Box.swift` |
| `php` | `.php` | `treemcp search definitions --file app/view.php --kind import` |
| `haskell` | `.hs` | `treemcp search definitions --file Main.hs --kind function --name run` |
| `zig` | `.zig` | `treemcp search callees --file src/main.zig --target main --scope src` |
| `csharp` | `.cs` | `treemcp search callers --file Api.cs --target Box.Run --scope .` |

PHP parses mixed markup. Include `<?php` in a snippet. Text outside PHP
tags contributes physical lines but supplies no PHP declarations.
An empty result for an untagged snippet says nothing about the same
code inside tags. For syntax outside the built-in kinds, use a custom
query such as `(test_declaration (string) @label)` with `zig`.

## Outline a file

Use `outline` for signatures. For a known implementation go directly to [source](#read-a-declaration).
The examples below assume a project with a file `src/worker.py` like this one.

```python
class Worker:
    def refresh(self):
        pass
```

Run the command from your project root, substituting your own file path.

```sh
treemcp search outline --file src/worker.py
```

The example returns two `evidence.entries` in source order. The first represents
`class Worker:` with `parent: null`. The second has `name: "refresh"`,
`qualifiedName: "Worker.refresh"`, `parent: 0` and `signature: "def refresh(self):"`.
The parent is the zero-based index of the enclosing declaration in this
result. Keep the language, path, `qualifiedName` and `range.startByte`
together to select an overload or repeated nested name. Recheck after edits.
Rows, byte columns and absolute UTF-8 byte offsets start at zero. Ends are
exclusive. Ranges cover the declaration including its body, decorators or
template header. C++ declarations sharing a type prefix use the individual
declarator ranges so each start is distinct.

| Grammar | Entries and qualification |
| --- | --- |
| Python | `class` and `function`, including methods, async functions, decorated and nested definitions. Dots separate lexical scopes. Assignments and imports are omitted. |
| C++ | `namespace`, `class`, `struct`, `union`, `enum`, `alias`, `field`, `variable`, `prototype` and `function`. Prototypes and definitions include methods. Keep explicit qualification and template arguments, e.g. `lib::Box<T>::get`. An out-of-line definition's parent is its lexical container. Unnamed scopes use `(anonymous)`. Local declarations inside functions and individual enumerators are omitted. |
| C | Functions, prototypes, variables, typedefs, structs, unions, enums and fields. Choose `c` or `cpp` explicitly for a shared header. |
| Rust | Modules, types, structs, enums, traits, implementations and functions. Qualification uses `::` and the implemented type. |
| JavaScript, TypeScript, TSX | Classes, functions, methods and variable-bound arrows and function expressions. TypeScript and TSX also include namespaces, interfaces, aliases and signatures. |
| Go | Type declarations, functions and methods. Receiver names qualify methods, e.g. `Box.Run`. |
| Java | Classes, interfaces, records, enums, constructors and methods. Class names qualify methods, e.g. `Main.run`. |
| Ruby | Modules and classes own methods by dotted path. Reopened classes yield separate entries. Keep `?`, `!` and `=` in local names. The header preserves `self.` on singleton methods. |
| Kotlin | The package selects a graph domain. A primary constructor stays in the class header. A secondary constructor uses `constructor`. Objects qualify members, including the unnamed `companion` token. Extension functions include the receiver, e.g. `String?.sizeOrZero`. Scripts expose declarations, excluding top-level execution. |
| Swift | Structs, classes, protocols and extensions own members. Initializers use `init`. Headers retain argument labels, type parameters and async markers. Protocol requirements without a body are prototypes. |
| PHP | Namespaces, classes, traits and interfaces qualify members with dots. An unbraced namespace entry spans its header and owns later declarations until the next namespace. |
| Haskell | The module selects a graph domain. Type signatures are prototypes. Consecutive equations with the same name form one function, from the first header through the last equation. The spelling and displayed header come from the first equation. Local functions use the enclosing function as owner. The limit is 4,096 equations per group. |
| Zig | A container takes the name of its binding. A `test` entry keeps its identifier or string label when present. It contributes no function or graph root. |
| C# | File-scoped and block namespaces qualify types. Each partial declaration and overload has its own range. Properties own accessors. Automatic accessors are prototypes. Local functions belong to their enclosing function. |

Signatures compact whitespace between tokens and omit comments, docstrings,
function bodies and member initializers. Lambdas in defaults appear as `...`.
Default arguments and decorators can contain literal values. The outline
includes private declarations and can show multiple preprocessor branches.
It does not evaluate macros, resolve types or decide visibility.

| Field | How to interpret it |
| --- | --- |
| `clipped` | The entry count, serialized entry budget or a signature length limit clipped the result. Check each `signatureTruncated`. `maxEntries` defaults to 256 (1–1,024) and `maxSignatureBytes` to 512 (1–2,048 UTF-8 bytes). |
| `status: partial` | Extraction could not finish part of the tree, e.g. at 96 traversal levels, an unreadable declarator or a qualified name over 1,024 UTF-8 bytes. A missing declaration may still exist. |
| `hasSyntaxErrors` | Tree-sitter recovered from a syntax error anywhere in the file. Check the source before relying on affected entries. |

The bundled C++ grammar can report recovery on a valid braced default such
as `Config options = {}`. The signature retains the braces and following
parameters. Treat the flag as a parser diagnostic.

### Outline several files

For independent overviews use one request with 1 to 16 items and unique
nonblank IDs of up to 128 UTF-8 bytes. For a project with a second Python
file named `src/task.py`, run

```sh
treemcp search outline --item src/worker.py --item src/task.py
```

Each `--item` supplies a file. The CLI assigns string IDs starting at
`"1"`. For custom IDs or ambiguous extensions use JSON. Add `projectRoot`
for MCP. Supply `file` and any `language` inside each item.

```json
{"operation":"outline","items":[{"id":"worker","file":"src/worker.py"},{"id":"task","file":"src/task.py"}],"explicitRanges":true}
```

Match `evidence.results` to `plan.items` by ID. Results follow input
order. Each `parent` index refers to that item's own entries. A malformed
item invalidates the request before reads. A read or parse failure returns
`failed` for the affected items and `partial` overall. An item with syntax
recovery can return provisional entries. Check each item's status.

Identical file paths share a read and each file and grammar pair shares
one parse. The common `maxEntries` applies to each item and
`maxSignatureBytes` to each signature. A shared 192 KiB entry budget
is spent by first occurrence of each file, then grammar, then matching
items. The last list can be clipped. Remaining items report `skipped`.
The whole call shares one deadline and a 16 KiB normalized plan limit.
The item limit is independent of `--max-batch-queries`. For several
custom patterns over shared paths use [batch search](#batch-search).

## Find related tests

Use one reverse search from the implementation. Include production files,
helpers and tests in the scope. Filtering the input down to test files can
remove intermediate calls. The default depth is three. Set it to one for
direct tests only. For all immediate callers use ordinary `callers`.

```sh
treemcp search tests --file checks/api.py --scope checks --target refresh --depth 2
```

Read `evidence.tests` for confirmed static paths. Each entry's `node` indexes
`evidence.nodes` for the test name, path and declaration range. Its `reason`
is `direct` or `helper`, and `detection` records how the test was recognized.
Each number in `edgePath` indexes `evidence.edges`, in order from test to
target. For example, `[1, 0]` means the test calls a helper at edge 1 and
the helper calls the target at edge 0. Cite the caller's file and the
edge's zero-based `range.startRow` for each step. The graph retains
alternative paths and repeated sites within the depth and output limits.

| Language | Recognized test syntax |
| --- | --- |
| Python, Ruby, C, C++ | Functions or methods starting with `test_`. C and C++ also recognize function bodies headed by `TEST`, `TEST_F` or `TEST_P`. |
| Go | `Test` followed by a non-lowercase character or the end of the function name in `_test.go`. |
| Rust | A preceding `#[test]` or qualified test attribute. |
| Java, Kotlin | `@Test`, `@ParameterizedTest` or `@RepeatedTest`, including qualified names. |
| Swift, PHP | `@Test` in Swift, `#[Test]` in PHP, or member names starting with `test`. |
| C# | `[Test]`, `[TestCase]`, `[TestMethod]`, `[Fact]` and `[Theory]`, including the `Attribute` suffix. |
| Haskell | Functions starting with `test_` or `prop_`. |
| Zig | `test` blocks with a string label, an identifier or no label. |
| JavaScript, TypeScript, TSX | `it` or `test` with a string literal and an inline arrow or function callback, including inside `describe` or `suite`. |
| Ruby blocks | `it`, `test` or `specify` with a literal label and a block without parameters, including in `describe`, `context` or `suite`. |

These are syntax conventions. TreeMCP does not check runner configuration,
framework identity, parameter types or whether a runner skips a test.
Computed labels, chained registrations like `it.skip`, named callbacks
and arbitrary closures can be missed. Annotations must belong to the
declaration in the syntax tree. For example, at the start of a Kotlin file
the parser can treat `@RepeatedTest(2)` as a separate expression and miss
the following test. Use a custom structural query for
other framework syntax. A matching import alone supplies no call edge.

`evidence.hints` contains weaker leads without a confirmed path. A name
hint matches `test_<target>` or case-insensitive `test<target>`. A file hint
points only to a file containing recognized tests with a matching stem,
such as `test_api.py`, `api_test.go`, `api.test.ts`, `api.spec.js` or
`ApiTest.java`. It never identifies a particular test. Hints share the
node budget and follow confirmed results. Keep them separate from paths.

## Review change impact

```sh
treemcp search callers --impact --file checks/api.py --target refresh --scope checks --depth 2
treemcp search callers --impact --scope checks --depth 2 --change '{"file":"checks/api.py","target":"refresh"}' --change '{"file":"checks/api.py","startByte":4,"endByte":11}'
```

Use a single search for up to 16 changes in the same grammar. The CLI
accepts one JSON object per `--change`. With `call symbol_search --args -`
send the equivalent object on stdin. Add `projectRoot` for MCP.

```json
{"operation":"callers","impact":true,"scope":"checks","depth":2,"changes":[{"file":"checks/api.py","target":"refresh"},{"file":"checks/api.py","startByte":4,"endByte":11}]}
```

- Supply either one ordinary call root or `changes`. Each change needs a
  project-relative `file`. Use a `target` with an optional `signature` or
  declaration `startByte`, or an exact declaration `startByte` alone.
  TreeMCP uses the first unambiguous file or qualified header target to
  select a grammar for the whole list and checks every change against it.
  For example, a `.cpp` file selects C++ even when a `.h` header comes first.
  Specify `language` when the list alone leaves the choice ambiguous.
- For a changed range supply `startByte` and exclusive `endByte` in the
  current file. Both must be UTF-8 boundaries. A nonempty interval maps
  to the smallest indexed callable enclosing the entire interval.
  Synthetic test callbacks and Zig test blocks can appear as callers.
  They cannot serve as change roots by name, offset or range. Split
  edits that cross declarations. For a deletion, set `deleted: true` on
  the old selector or interval to prevent matching replacement code.
- `evidence.changes` follows input order. A `mapped` result identifies a
  graph node. Repeated changes can point to the same node. Report
  `unmapped`, `deleted`, `stale`, `ambiguous`, `partial` and `skipped` entries
  as gaps in the review. `clipped` identifies roots lost to output limits.
  Check diagnostics for unreadable files. Offsets alone cannot detect a
  replacement at the same position.
- `evidence.impact` contains a `node`, minimum `hops`, `reason` and
  `edgePath` for each returned definition. A root has zero hops. A direct
  or transitive caller has one example shortest path to its nearest root.
  Ties follow graph order. `affectedFiles` lists distinct node files in
  first discovery order, including root files. Each unique root file
  consumes one slot before the additional scope is scanned.

Both searches use the [graph rules](#trace-callers-and-callees) below.
Inspect partial scans, clipping, unresolved calls and ambiguities separately.
An empty result concerns only supported static paths in the selected
scope and depth. TreeMCP does not read a diff or run tests. Runtime
coverage and the safety of a change remain unknown.

## Trace callers and callees

For a known target go straight to the graph. From your project root run

```sh
treemcp search callers --file src/worker.py --scope src --target Worker.refresh
```

For an overload, supply a signature, or copy `qualifiedName` and
`range.startByte` from an outline entry into `target` and `startByte`.
Refresh the selection after edits. A mismatched name or offset produces
`stale`. A name matching several definitions produces `ambiguous`. The
offset and name cannot detect a replacement that preserves both.
Overload selection checks matching declarations independently of outline
display limits. It shows up to eight candidates. If a candidate signature
exceeds 2,048 UTF-8 bytes, use its `startByte` to disambiguate.

The root file is always read first under the single-file rules. Specify
`scope` explicitly for both incoming and outgoing calls.
The same grammar applies to every file. The normal extension, directory,
ignore, `include` and `exclude` filters apply to this additional scope. Paths
may overlap. Imports only select among definitions in the scanned files.

### Read a graph

- Use `callees` for outgoing edges and `callers` for incoming edges. Inside `evidence`,
  `nodes[0]` is the root. Each node has a path, qualified name and declaration
  range. The zero-based `caller` and `callee` indices in `edges` always point
  in the direction of the call. `spelling` names the expression being called.
  Insignificant whitespace and comments between name components are omitted.
  For Rust, `f::<T>()` has the callee spelling `f`.
  The edge's `range` spans the call including arguments in the caller's file.
- Each level visits the root file first, then other files in depth-first
  order with case-sensitive UTF-16 filename sorting. Sites within a file
  follow syntax tree order, outer call first. Each definition expands once.
  Repeated calls, recursion and edges back to an earlier level remain visible.
- `ambiguous` lists sites with multiple matching definitions and up to eight
  candidate locations. `unresolved` reports `shadowed` names, `indirect`
  expressions, `dynamic` dispatch or `notFound`. Complex targets such as
  immediately invoked lambdas use `(expression)` to omit their bodies.
  A complex receiver with an identifiable method keeps the final name,
  for example `(expression).save`.
  Both lists include the caller location. Incoming searches show ambiguous
  sites containing a current target and unresolved sites with a matching
  final name. These are leads for inspection. Neither list expands the graph.
- Check `scanned.files`, `scanned.filesRead`, `scanned.treeBuilds` and `diagnostics`.
  `partial` means a scan, parse or extraction could not finish reliably,
  including syntax recovery (`hasSyntaxErrors`). `clipped` means a limit
  shortened output. `filesTruncated` and `candidatesTruncated`
  identify clipped lists. An empty incoming result means no supported
  caller was found within the examined scope. Indirect calls, aliases and
  code outside that scope can still invoke the target.

### Resolution rules

TreeMCP follows direct calls inside named function bodies when the syntax
identifies a single candidate. Calls through a parenthesized identifier
retain the original spelling. Parameters and recognized assignments or
local declarations conservatively shadow a name in their scope. The graph
tracks JavaScript and TypeScript blocks, function-scoped `var` bindings,
destructuring and catch parameters. It also recognizes Rust bindings in
`for`, `if let`, `while let` and `match`, Python pattern captures,
comprehension targets and `with` and `except` aliases. Local class methods
keep their class qualification.
A Rust `let` or local Go `:=` or `var` declaration takes effect after its
initializer. In `let f = f();` the call can resolve to the outer function.
In Python, `import pkg.a` and `import pkg.b` share the name `pkg`.
A later `from other import pkg` or `def pkg` in the same scope replaces
that binding and its imported paths. If two imports conflict because
one is conditional, the call stays unresolved. A subsequent
unconditional import can settle the name. Calls in a function body use
the local import in effect at the call's source position. Module globals
use the final binding. If an enclosing function rebinds a captured name,
calls through that name in a closure stay unresolved.
In TypeScript and TSX, `import type` creates no callable bindings. In
`import {type View, render} from './ui'`, only `render` can resolve through
that import. An unresolved call may still appear while editing the file.
In Go, receivers, named results and range variables introduce bindings.
Each switch or select clause has its own scope. In C++, a range variable
becomes visible after the range expression. Java uses separate lookup for
method names and receiver variables, including fields and loop variables.
It does not infer types, evaluate build configuration or imports, choose
overloads by argument types, or model control flow. Top-level execution,
default arguments and anonymous callback bodies are outside the graph.

| Grammar | Supported lookup and boundaries |
| --- | --- |
| Python | Nested functions, file-level definitions, explicit class qualification, `import` and `from … import` with aliases. Absolute module names start at the project root. Relative imports start at the file's directory and stay unresolved if they go above the project root. The longest matching imported module prefix wins within a scope. Instance calls such as `self.run()` are dynamic. |
| C | Direct identifiers across selected files. File-local static definitions take priority in their own file. Function pointers are indirect or shadowed. |
| C++ | As for C, plus lexical class and namespace prefixes and explicit `::` qualification. Members of unnamed namespaces are visible in their enclosing namespace within the same file and keep `(anonymous)` in the reported name. Fields can hide free functions. Methods inside conditional directives are inspected across branches. Receiver calls and definitions marked `virtual` are dynamic. No preprocessing, header inclusion, inherited lookup or template instantiation. A virtual declaration elsewhere may be invisible. |
| Rust | Nested functions, lexical modules, qualified functions in the same file and `modname::function` in a sibling `modname.rs`. Within the file, `self::` and `super::` select the current and parent module. `crate::` starts at the current file's top level. No crate loading, traits, `use` expansion or receiver dispatch. |
| JavaScript, TypeScript, TSX | Lexical functions, variable-bound arrows, functions and generators, recursive calls by the expression's own name, qualified static methods and named imports from relative modules. Named imports match explicit named exports, including local export aliases. A default export alone supplies no named binding. Each grammar searches its own extensions. An explicit supported extension selects that exact file. Extensionless lookup preserves dots in names such as `lib.test`. If several files share a stem, calls stay ambiguous or unresolved even when just one file exports the name. No package resolution or re-export traversal. |
| Go | Direct functions in the same directory and package. Receiver methods can be roots. Selector calls stay dynamic. |
| Java | Lexical classes and explicit class qualification within one package. Follow static, private and final methods. Instance dispatch and external imports are outside the supported rules. |
| Ruby | Direct calls in method bodies, including ordinary blocks, and constant-qualified singleton calls. Receiver variables and reflective sends stay dynamic. A bare identifier without call syntax is ambiguous with a local variable and is skipped. Loading order and mixins are unknown. |
| Kotlin | Direct calls in the same package, explicit import aliases and object or companion paths. For a companion named `Util`, both `Box.work()` and `Box.Util.work()` can identify the method. An unnamed companion accepts `Box.Companion.work()`. Nullable receiver dispatch and overload selection need type information. |
| Swift | Direct names and dotted paths across selected files. Overloads stay ambiguous regardless of labels. No module loading, protocol dispatch or inferred receiver types. |
| PHP | Direct functions and named static calls. Call resolution ignores ASCII case and preserves the spelling in the source. Root selectors remain case-sensitive. Function aliases are separate from class and namespace aliases, including in grouped imports. A leading backslash selects the global namespace. `namespace\` selects the current namespace. Both bypass aliases. Only an unqualified function without an import can fall back to the global namespace. Variable calls and instance dispatch stay unresolved. No autoloading or trait expansion. |
| Haskell | Named applications, infix operators, lexical `let` and `where` bindings and qualified module imports. A chain of curried applications contributes one site. No type-class selection, evaluation or implicit Prelude lookup. |
| Zig | Direct calls, container members and literal relative `.zig` imports. Built-ins and test bodies create no direct edges. Function values can shadow names. No evaluation of `comptime`. |
| C# | Direct calls, using aliases, local functions and dotted type paths across partial declarations. No overload selection by type, inheritance search or virtual dispatch. |

For all supported grammars, use a signature or declaration start to select an
overloaded root. This does not disambiguate a call site. Anonymous closures
have no separate root and their calls and decisions are omitted. Ordinary
Ruby blocks are counted within the owning method.

### Graph limits

| Argument | Default | Range |
| --- | ---: | ---: |
| `depth` in hops | 1 for calls, 3 for tests | 1–8 |
| `maxFiles` including the root | 256 | 1–2,048 |
| `maxNodes` including the root | 128 | 1–512 |
| `maxEdges` across resolved, ambiguous and unresolved sites | 256 | 1–1,024 |
| `deadlineMs` | 30,000 | 1–300,000 |

Reaching the requested depth completes the requested traversal. The graph
entry budget is 240 KiB. The file list has a separate 32 KiB path budget,
diagnostics have 16 KiB and 16 entries, and the full reply has 1 MiB.
The [request-local index](https://github.com/sigdev2/treemcp/blob/main/docs/development/architecture.md#call-graphs)
also has fixed limits. An expired request returns a deadline error.
One MCP session admits one graph at a time, including dependency searches and repository maps.

## Batch search

Pass these arguments to `batch_search` to find Python functions and classes in
one pass. Give each item a unique ID.

```json
{
  "paths": ["src"],
  "queries": [
    {"id": "functions", "language": "python", "query": "(function_definition name: (identifier) @name)"},
    {"id": "classes", "language": "python", "query": "(class_definition name: (identifier) @name)"}
  ],
  "maxTotalMatches": 100
}
```

Items return in input order. Earlier items get first use of shared match and
response budgets. Put higher-priority items first or rerun a truncated item
separately. Each item sorts its matches by UTF-8 path, first capture
range, pattern index and ordered captures across the files actually searched.
A file limit or deadline can change which files contribute to a partial result.
An invalid grammar or query gives that item an error. Other items can succeed.
A malformed request or a byte budget too small for the required metadata
fails the call.

| Batch input        |    Default | Range                                                                                                                              |
| ------------------ | ---------: | ---------------------------------------------------------------------------------------------------------------------------------- |
| Queries per call   | Maximum 16 | 1 to the configured maximum. Set `--max-batch-queries N` (1–64) at startup or before `call`. All queries together may use 256 KiB. |
| Item ID            |   Required | 1–128 UTF-8 bytes                                                                                                                  |
| Item `maxMatches`  |        100 | 1–200                                                                                                                              |
| `maxTotalMatches`  |        200 | 1–200                                                                                                                              |
| `maxFiles`         |     10,000 | 1–10,000                                                                                                                           |
| `maxResponseBytes` |      8 MiB | 128 KiB–8 MiB, including the full reply                                                                                            |

In `stats`, `filesVisited` counts eligible files admitted for reading,
`filesRead` includes binary files discarded after reading, and `filesParsed`
counts distinct files yielding a tree. `treeBuilds` counts successful
file/grammar parses and `queryExecutions` counts item/file searches.

## Limits and concurrent calls

| Resource                | Limit                                                                                                                                                                                                                                                                              |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Workspace input         | 8 MiB per file by default, 64 path components, 4,096 UTF-8 bytes per selector. Up to 64 selectors and 64 patterns per filter list, 512 UTF-8 bytes per pattern.                                                                                                                               |
| Workspace scan          | 10,000 candidate files, 100,000 directory entries across the main traversal, up to 16 diagnostics. On POSIX a fallback listing to verify ignore filenames or reopen a changed file has its own 100,000-entry limit. The two ignore filenames share a single listing per directory. |
| Ignore rules            | 64 KiB per file, 512 UTF-8 bytes per pattern, 256 active rules including ancestors                                                                                                                                                                                                 |
| Inline source and query | 512 KiB source, 65,536 UTF-8 bytes per query, at least one pattern. Up to 128 nested pattern levels, including field prefixes, groups and alternations. Sibling patterns reuse the same level.                                                                                     |
| Tree output             | `maxDepth` defaults to 8 (0–64), `maxNodes` to 256 (1–2,048)                                                                                                                                                                                                                       |
| Single search           | `maxMatches` defaults to 100 (1–1,000). Up to 64 captures per match and 1,024 UTF-8 bytes of text per capture.                                                                                                                                                                     |
| Complex queries         | Three capture bindings per query step, 256 in-progress matches. A query with a repeated capture accepts trees of up to 21,845 nodes.                                                                                                                                               |
| Single response         | 240 KiB for node, skeleton or match entries, 1 MiB for the wire reply. Incoming MCP records can contain 1 MiB before the newline. |

### Workspace source size

The operator can set `--max-file-size BYTES` once at process startup. Both
stdio MCP and standalone CLI accept decimal bytes from 8388608 (default)
through 33554432. For example, to allow 16 MiB files on each interface, use

```sh
treemcp --workspace-root /project --max-file-size 16777216
treemcp --workspace-root /project --max-file-size 16777216 search outline --file src/api.py
```

The limit covers every workspace source read, including a retry after a
change. Tool arguments cannot change it. The `startByte`, `row` and `column` maxima in
`symbol_search` discovery track the configured cap so you can select a
declaration beyond the default 8 MiB. Inline input, ignore files,
queries, protocol frames and replies keep their own limits.

A dense tree can exhaust the separate parser allocation budget even in a
small file. Increasing the byte limit will not fix this. A failed parse
returns a diagnostic, and a scan can return partial results. Avoid claims
of absence for skipped files. Reduce `--workers` to reduce concurrent memory
use. See [runtime limits and isolation](https://github.com/sigdev2/treemcp/blob/main/docs/development/security.md#runtime-isolation-policy).

### Scheduling

`query_validate`, `syntax_tree`, `structural_search`, `batch_search` and
`symbol_search` accept `deadlineMs` (1–300,000 ms, default 30,000).
Omit it for `languages`, `check_workspace` and `release_workspace`.
The [workspace check](https://github.com/sigdev2/treemcp/blob/main/docs/development/protocol.md#custom-queries-and-syntax-trees)
has a fixed five-second budget.

Over stdio, timing starts when the server reads the chunk containing
the frame's final newline. Transport handoff and scheduler queue time count.
An expired single call reports `Request deadline
exceeded`. MCP clients can send `notifications/cancelled` with the original
ID in `params.requestId`. Cancellation before publication suppresses the reply.
Deadlines and cancellation are cooperative. Tree-sitter query compilation and
an in-progress filesystem operation can delay the reply, release of a worker,
and shutdown after stdin closes. This includes I/O on slow local or network volumes.

A repeated capture in any pattern can make the entire query ineligible on a
large tree. Put independent patterns in separate batch items so that an item
with a simple pattern can still return matches on the same file.

Set `--workers N` (alias `--batch-workers`) to use 1–8 shared search workers.
Supply each of `--workspace-root`, `--workers` and `--max-batch-queries` at
most once per invocation. Both worker option names count toward the same limit.
The default uses the logical CPUs available to the process at startup,
including CPU affinity, with a minimum of one and a maximum of eight.
On Linux, TreeMCP also checks visible cgroup v2 CPU quotas under
`/sys/fs/cgroup`. The tightest quota applies, rounded up to a whole CPU.
For example, a quota of 1.5 CPUs allows two workers if the affinity mask
permits both. An explicit worker count overrides this automatic choice.
The count controls the shared pool. Each individual `symbol_search`
request uses one worker.

One batch runs per session. If a call receives
overload error `-32001`, let outstanding work finish before retrying. Start a
fresh process if the session has used all 16,384 request IDs.

# Search reference

[First search](README.md) · [Languages](#grammar-selection) · [File filters](#workspace-files) · [Custom patterns](#search-a-project) · [Limits](#limits-and-concurrent-calls)

## Plan a search

Run `treemcp search` from the project root. Replace the sample paths and
names with yours. The CLI prints JSON. Each command works on its own.

```sh
treemcp search definitions --language python --scope src --kind function
treemcp search outline --file src/worker.py
treemcp search callers --language cpp --file lib/cache.h --scope lib --target clear --signature "void clear()"
treemcp search callees --file app/main.cpp --scope app --target main --depth 2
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

Use `--file` for a specific file and `--scope` for a directory or a set
of files. Repeat `--scope` to combine locations. Use `.` for the project.
From a subdirectory put `--workspace-root <project-directory>` before
`search`. For example, `--scope src` still means the project's `src`.

- For `definitions`, `references` and `metrics` with `--scope` and no `--file`, specify `--language`. Repository maps and dependencies can span languages. A file usually supplies its language through the extension.
- Narrow scans with `--include` and `--exclude`. Most built-in searches scan up to 256 files by default. Raise `--max-files` to at most 2,048 or split the scope.
- Add `--dry-run` to preview options without reading the project. Omit it to run the search.

### Use JSON or MCP

Pass each built-in example as one JSON object to `treemcp call symbol_search --args -`
on standard input. In MCP call `symbol_search` and add `projectRoot` with the
absolute editor project path. Omit that field in the CLI. For example,
`maxFiles` in JSON corresponds to `--max-files` in a command.

Commands with inline JSON in `--item`, `--change` or `--args` use Bash
quoting. In Windows PowerShell 5.1, pipe the corresponding JSON instead.
Save the following object as `request.json` and run
`Get-Content -Raw request.json | treemcp call symbol_search --args -`.
Replace `symbol_search` with `query_validate` for a query check.

```json
{"operation":"definitions","language":"python","scope":"src","kinds":["class","function"],"exclude":["generated/"],"dryRun":true}
```

Check `status`, `next` and `evidence` even when the command exits successfully.

| Status | What to do |
| --- | --- |
| `planned` | Review the plan. Remove `dryRun` to search and get evidence. |
| `complete` | Use the returned locations. For calls and imports, cite the file containing the call or import. |
| `empty` | No matches in the searched scope under the selected rules. Only this status supports an absence claim within those limits. |
| `partial` | Inspect `scanned`, diagnostics and `limitsReached`. Some work or files may be missing. |
| `clipped` | Output was shortened. Narrow the search. The `clipped` flag can also accompany a partial result. |
| `ambiguous` or `stale` | Choose a candidate or refresh your selection after edits. |
| `projectMismatch` | Check the [project root](opencode.md#troubleshooting). No files were searched. |
| `invalid`, `unsupported` or `failed` | Read the diagnostic and correct the arguments or access problem. |

## Map a repository

Start here to see languages, directories, likely entry points and the
files most often imported by other files.

```sh
treemcp search repository_map --scope navigation
```

```json
{"operation":"repository_map","scope":["navigation","navigation/jobs.cpp"],"maxEntries":5}
```

Look in `evidence.inventory`. For example, `main` suggests a possible
entry point. Check how the application starts before relying on it.
`maxEntries` limits each list separately (default 10, maximum 1,024).
A clipped list still has totals. A partial map counts only the files examined.

### Mixed-language discovery

Maps and dependencies include all recognized extensions by default.
Overlapping paths count once. Headers ending in `.h` count as C++.
Use `--language c` to restrict the search to C and include C headers.

## Trace module dependencies

```sh
treemcp search dependencies --scope navigation --file navigation/jobs.cpp
treemcp search dependencies --scope navigation --file navigation/cache.h --direction reverse
```

The first command follows imports. The second finds files that import the
specified file. Set `depth` from 1 to 8. To find a shortest path, set a
`destination` and check `pathFound` and `edgePath`.

```json
{"operation":"dependencies","scope":"navigation","file":"navigation/jobs.cpp","destination":"navigation/cache.h","depth":2}
```

Each entry in `evidence.imports` points from the importing file to the
imported file, even in reverse mode. `edgePath` indexes these entries
starting at zero. Only resolved imports can extend a path.

### Static module rules

Keep both ends of an import in scope. A starting file counts even outside
the filters. A local import can stay unresolved when its provider is
missing or ambiguous. External packages, build settings and dynamic
loads can fall outside the [rules for your language](../development/languages.md#module-resolution).

## Outline a file

For example, save the following as `src/worker.py` in a sample project.

```python
class Worker:
    def refresh(self):
        pass
```

```sh
treemcp search outline --file src/worker.py
```

Look for `Worker` and `Worker.refresh` in `evidence.entries`. Each entry
gives a signature, location and optional parent. Copy `qualifiedName` to
select an implementation. Private declarations may appear. Check
`signatureTruncated` before matching long signatures.

### Outline several files

```sh
treemcp search outline --item src/worker.py --item src/task.py
```

Use 1–16 items. The CLI assigns IDs starting at `"1"`. For custom IDs
or ambiguous extensions, use JSON.

```json
{"operation":"outline","items":[{"id":"worker","file":"src/worker.py"},{"id":"task","file":"src/task.py"}],"explicitRanges":true}
```

Read `evidence.results` in input order. Match items by unique ID. Check
each status separately. One missing file can leave other results usable.

## Find definitions by name

```sh
treemcp search definitions --language cpp --scope lib --kind method --name clear --details
treemcp search definitions --file src/worker.py --kind variable --kind import
treemcp search definitions --file src/worker.py --kind method --owner Worker --prefix ref
treemcp search definitions --file src/worker.py --kind method --qualified-name Worker.refresh
```

| Option | Select |
| --- | --- |
| `--kind` | Classes and functions by default where available. Repeat for more kinds. Functions include methods. Use `method` for methods alone. |
| `--name` or `--prefix` | Exact spelling or the start of a name, case-sensitive. Keep punctuation and quotes for literal import paths. |
| `--owner` | An immediate owner from an outline, optionally with a name or prefix. |
| `--qualified-name` | A complete name by itself. Use `::` for C, C++ and Rust, and `.` elsewhere. |
| `--details` | Include signatures and declaration locations where available. |
| `--max-matches` | Limit matches per kind, default 100 and maximum 200. |

Check `treemcp call languages` for [available kinds](../development/languages.md#definition-kinds).
Python import results show the local alias when present. For example,
`from pkg import run as start` returns `start`. The spelling alone cannot
tell you whether the source used `as`.

Owner and qualified-name filters exclude imports, variables and Python
type aliases. If the server limits searches to one kind, request each
kind separately. Use [outline](#outline-a-file) for prototypes.

### Use the same coordinates across searches

Add `--explicit-ranges` to definitions or outlines. Use `nameRange.startByte`
with `node_at` and `declarationRange.startByte` with a graph or source
selector. A decorator can start before the name. Without this option
`range` points to the name in definitions and the declaration in outlines.

## Find identifier occurrences

```sh
treemcp search references --file src/worker.py --name refresh
treemcp search references --language python --scope src --name refresh
```

Look in `evidence.references`. These are exact names in code. Comments
and plain string contents are excluded. A `call` role may refer to an
unrelated function with the same name. Use [callers](#trace-callers-and-callees)
to check the connection.

| Role | Typical site |
| --- | --- |
| `definition` | A declaration name, simple parameter or binding |
| `import` | A name or alias in an import, use or using directive |
| `call` | A directly invoked name, including a called member |
| `member` | A selected member or qualified component |
| `value` | Other identifier positions, including arguments and receivers |

## Inspect documentation

```sh
treemcp search outline --file src/worker.py --documentation --max-doc-bytes 128
treemcp search definitions --file src/worker.py --kind method --missing-docs
```

`--documentation` shows attached documentation with a short excerpt.
`--max-doc-bytes` controls excerpt length (1–2,048 bytes, default 256).
`--missing-docs` lists only missing documentation. Use it without an
excerpt limit. A blank line breaks the link between a leading comment and its declaration.
Check [language conventions](../development/languages.md#documentation) and treat syntax errors
or `incomplete` results as uncertain.

## Read a declaration

```sh
treemcp search source --file src/worker.py --target Worker.refresh --kind method
```

```json
{"operation":"source","file":"src/worker.py","target":"Worker.refresh","maxTextBytes":4096}
```

Read `evidence.source.text`. The slice includes attached decorators and
the function body. To select an overload pass the displayed `signature`
or the declaration's `startByte`. If the result is `ambiguous`, pick a
candidate. When declarations share a statement, use the candidate's
`startByte` to select one. The returned text can include the whole shared
statement. If the result is `stale`, refresh the outline.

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

Use up to 16 items with unique IDs. Keep `file`, `target` and any
`kind`, `language` or overload selector inside each item. Read successful
rows in `evidence.results` even if another failed. For a helper you only
discover in a returned body, make a second request.

## Trace callers and callees

```sh
treemcp search callers --file src/worker.py --scope src --target Worker.refresh
```

Use `callers` for incoming calls or `callees` for outgoing calls. Include
the other files in `scope`. For an overload, supply a signature as shown
in the outline or select a declaration by its start byte.

```json
{"operation":"callers","language":"cpp","file":"lib/cache.h","scope":"lib","target":"clear","signature":"void clear()"}
```

### Read a graph

`evidence.nodes[0]` is the target. Each edge's `caller` and `callee` index
the nodes. Its range locates the call in the caller's file. For example,
if `main` calls `run` and `run` calls `leaf`, use `--depth 2` to follow both
steps from `main`.

### Resolution rules

Only a unique match under the [language rules](../development/languages.md#call-resolution)
extends a path. Check `ambiguous` and `unresolved` separately. Dynamic
calls, aliases or code outside your scope can hide real callers. Choosing
an overload as the root cannot resolve an ambiguous call site.

### Graph limits

| Argument | Default | Range |
| --- | ---: | ---: |
| `depth` in hops | 1 for calls, 3 for tests | 1–8 |
| `maxFiles` including the root | 256 | 1–2,048 |
| `maxNodes` including the root | 128 | 1–512 |
| `maxEdges` across resolved, ambiguous and unresolved sites | 256 | 1–1,024 |
| `deadlineMs` | 30,000 | 1–300,000 |

Maps, dependencies and call graphs share one active slot per MCP session.
If the server is busy, wait for that search to finish before retrying.

## Find related tests

```sh
treemcp search tests --file checks/api.py --scope checks --target refresh --depth 2
```

Keep helpers and tests in scope. Set `--depth 1` for direct tests.
`evidence.tests` shows direct and indirect calls. Follow `edgePath`
from test to target. `hints` contains weaker name or file matches.
TreeMCP recognizes [common test conventions](../development/languages.md#test-detection).
It cannot tell which tests a runner will actually execute.

## Review change impact

```sh
treemcp search callers --impact --file checks/api.py --target refresh --scope checks --depth 2
treemcp search callers --impact --scope checks --depth 2 --change '{"file":"checks/api.py","target":"refresh"}' --change '{"file":"checks/api.py","startByte":4,"endByte":11}'
```

```json
{"operation":"callers","impact":true,"scope":"checks","depth":2,"changes":[{"file":"checks/api.py","target":"refresh"},{"file":"checks/api.py","startByte":4,"endByte":11}]}
```

Use a target or a list of changes in the same language. Byte ranges end
just after the change. Split edits crossing declarations. Mark a removed
selector with `deleted: true` to avoid matching replacement code.

Check `evidence.changes` for unmapped changes. `impact` gives minimum
hops and a shortest example path to a changed definition. `affectedFiles`
includes the roots. Run the relevant tests before deciding a change is safe.

## Measure source code

```sh
treemcp search metrics --file src/worker.py --details
treemcp search metrics --file src/worker.py --min-complexity 1 --min-lines 2 --breakdown
treemcp search metrics --scope src --language python --totals-only
treemcp search metrics --language python --scope src --exclude 'src/generated/**' --max-files 50
```

```json
{"operation":"metrics","language":"python","scope":"src","details":true,"maxEntries":100}
```

Read `evidence.totals` for lines, declarations and functions. A line
with both code and comments counts as code. Use `--totals-only` for a
scope or `--details` to inspect individual functions.

- Each function starts at one complexity point. Decisions such as loops and conditions add points. `--breakdown` shows [what counted](../development/languages.md#complexity). Nested functions have their own scores.
- Combine `--min-lines`, `--min-complexity` and `--min-nesting` to keep functions meeting all thresholds. Filtering or clipping the details leaves totals unchanged.
- A partial result may omit files or include estimates from damaged syntax.

## Inspect a syntax node

```sh
treemcp search node_at --language python --file src/worker.py --row 1 --column 8 --max-text-bytes 32
```

```json
{"operation":"node_at","language":"python","file":"src/worker.py","row":1,"column":8,"maxTextBytes":32}
```

Pass a byte offset (`startByte`) or a row and byte column. In the
[example file](#outline-a-file), this points to `refresh`. The nearest
parent is a function definition. Choose a character boundary.

| Option | Default | Range and effect |
| --- | ---: | --- |
| `maxAncestors` | 8 | 0–32 named parents, nearest first |
| `maxChildren` | 0 | 0–64 direct named children in source order, skipping missing tokens |
| `maxTextBytes` | 0 | 0–4,096 bytes from the selected node only, rounded down to a UTF-8 boundary |

## Grammar selection

Use `treemcp call languages` for the installed list and supported operations.
If your client validates responses, refresh its [languages schema](../../schemas/languages.json).
Each language now includes `operations`, `templateVersion` and `definitionKinds`
alongside `id` and `extensions`.

Extensions are case-sensitive. For `.h` specify `c` or `cpp`. For a PHP
snippet include the opening `<?php` tag.

| Language ID | Extensions | Language ID | Extensions |
| --- | --- | --- | --- |
| `c` | .c .h | `cpp` | .cpp .cc .cxx .C .hpp .hh .hxx .h |
| `python` | .py .pyi | `rust` | .rs |
| `javascript` | .js .jsx .mjs .cjs | `typescript` | .ts .mts .cts |
| `tsx` | .tsx | `go` | .go |
| `java` | .java | `ruby` | .rb |
| `kotlin` | .kt .kts | `swift` | .swift |
| `php` | .php | `haskell` | .hs |
| `zig` | .zig | `csharp` (C#) | .cs |

## Workspace files

Use exact names with forward slashes relative to the project root.
Use `.` alone for the root. Avoid absolute paths, `..`, hidden files,
symlinks, device names and filenames ending in a space or a dot.
Files must contain UTF-8 text without NUL bytes.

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

For example, include the `docs` directory in a custom Python search.

```sh
echo '{"language":"python","query":"(identifier) @name","paths":["docs"]}' | treemcp --remove-ignore-dir docs call structural_search --args -
```

To start an MCP server that includes `docs` and skips `vendor`, run

```sh
treemcp --remove-ignore-dir docs --add-ignore-dir vendor
```

### Globs and ignore files

With `scope` or `paths`, `include` selects files and `exclude` skips files
or directories. Globs are case-sensitive. A bare name matches anywhere, a
leading or internal slash anchors the pattern at the root, and a trailing slash
selects directories in `exclude`. A trailing slash in `include` is an error.
Use `src/**` to include files beneath the root's `src` directory.
Within one component use `*`, `?` or bracket classes.
A whole `**` spans directory levels, so `src/**/*.py` also finds `src/main.py`.

Searches honor each directory's `.gitignore`
then `.ignore`, from the root down, including for tracked files. The last
matching rule wins. A leading `!` can restore a file while its parent remains
searchable. Patterns use Git syntax and match UTF-8 bytes case-sensitively.
An unreadable or invalid ignore file skips its subtree and gives a diagnostic.
Scoped searches skip hidden entries, symbolic links, reparse points and
binary files. An explicit file can return an error instead.

## Search a project

For custom patterns, use `treemcp call TOOL --args -` or the corresponding
MCP tool. The CLI uses the current directory or `--workspace-root`.
When using MCP with files, call `check_workspace` with the absolute
`projectRoot`. On success, pass the returned `workspaceId` at the top
level of the file request. This is required in multi-project mode and
optional in project mode. For inline `source` omit the ID.

| Tool | Use it to… |
| --- | --- |
| [languages](../../schemas/languages.json) | See grammar IDs, kinds and extensions. |
| [symbol_search](../../schemas/symbol_search.json) | Run the [built-in searches](#plan-a-search) using `projectRoot` directly. |
| [syntax_tree](../../schemas/syntax_tree.json) | Explore node types in `source` or a single `path`. |
| [query_validate](../../schemas/query_validate.json) | [Check a pattern](#explain-a-query) before searching. |
| [structural_search](../../schemas/structural_search.json) | Search `source`, `path` or `paths` for one pattern. |
| [batch_search](../../schemas/batch_search.json) | [Run several patterns](#batch-search) on the same files. |
| [check_workspace](../../schemas/check_workspace.json) | Confirm the project and get a session ID for it. |
| [release_workspace](../../schemas/release_workspace.json) | Free the slot when finished. Recheck the project after release or reconnect. |

To find Python function names, pass these arguments to `structural_search`.
Use the confirmed ID for MCP file searches. The capture `@name` returns the identifier and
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

| Predicate | Meaning |
| --- | --- |
| `#eq?`, `#not-eq?` with a literal | Every occurrence of the capture must equal or differ from the string, respectively. |
| `#eq?`, `#not-eq?` with two captures | Compare occurrences pairwise in capture order. Both sequences must have the same length. |
| `#any-of?` | Every occurrence must equal one of the supplied strings. Supply at least one. |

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

Read `valid` and the error position. With `explain`, check for broad
wildcards, repeated captures and multiple roots. Warnings suggest
possible improvements. They do not invalidate the query.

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

| Batch input | Default | Range |
| --- | ---: | --- |
| Queries per call | Maximum 16 | 1 to the configured maximum. Set `--max-batch-queries N` (1–64) at startup or before `call`. All queries together may use 256 KiB. |
| Item ID | Required | 1–128 UTF-8 bytes |
| Item `maxMatches` | 100 | 1–200 |
| `maxTotalMatches` | 200 | 1–200 |
| `maxFiles` | 10,000 | 1–10,000 |
| `maxResponseBytes` | 8 MiB | 128 KiB–8 MiB, including the full reply |

## Read a search result

Ranges use zero-based rows and **UTF-8 byte** columns. The end is exclusive.
Add one to the row for an editor line number. Each range refers to the contents
read from that file. Files in the same search can reflect edits made at different times.

For a pattern, add a named capture such as `(identifier) @name` to
get text and a location. Check these flags on every batch item.

| Field | How to use it |
| --- | --- |
| `truncated` | A display limit omitted nodes, matches, captures or text. Narrow the scope or adjust the relevant limit. `capturesTruncated` and `textTruncated` locate clipping. Ranges still cover the full capture. |
| `incomplete` | Some work could not finish. Check diagnostics for file or traversal problems, and simplify a query that exhausts cursor capacity. |
| `hasSyntaxErrors` | The parser recovered from errors in the source. Inspect the affected locations before relying on them. |
| `deadlineExceeded` (batch) | Only part of the scope may have been examined. Narrow the scope or increase `deadlineMs`. |

An empty match list with both `truncated` and `incomplete` false means the search
finished with no matches in eligible inputs. For a batch, check each item's flags and error.

## Limits and concurrent calls

### Workspace source size

The default is 8 MiB per file. Set `--max-file-size` before `search`
or `call` to accept up to 32 MiB. Very complex files can still fail.
Narrow the scope or reduce `--workers` if memory is scarce.

For a 16 MiB cap, use the first command to start a server or the second
for one search. Replace `/project` with your project directory.

```sh
treemcp --workspace-root /project --max-file-size 16777216
treemcp --workspace-root /project --max-file-size 16777216 search outline --file src/api.py
```

For a custom pattern, keep the query within 64 KiB and inline text within
512 KiB. `maxMatches` defaults to 100 and accepts up to 1,000 for a single
pattern. Use `--workers` with 1–8 workers to adjust concurrency.

### Scheduling

Use `deadlineMs` for searches, syntax trees and query validation
(1–300,000 ms, default 30,000). For a busy server (`-32001`), wait
for outstanding requests to finish. One batch can run per session at a
time. Start a new session if request IDs are exhausted.

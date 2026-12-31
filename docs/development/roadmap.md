# Roadmap

## Performance and stability checks

- [x] Calibrate Windows and Linux (WSL2) separately on the local machine
  reserved for the runs. Verify each set of limits with a fresh same-binary
  run and a controlled slowdown. Require both [local performance checks](search-performance.md#check-a-release-candidate)
  before tagging subsequent releases.
- [x] Run the [five-hour search soak](testing.md#soak) on `main` in GitHub
  Actions. Verify progress, memory growth after warm-up and clean shutdowns.
  [Post-release verification, 2026-12-14](release-evidence.md#post-release-verification-2026-12-14)

### Pre-release search soak

- [x] Keep the classic workload, add a mixed profile covering stages 8–15
  and pace the same scenarios across one long-lived process. Check the
  [soak evidence](testing.md#acceptance-and-evidence) and all three short
  profiles in Linux Release CI.
- [ ] Run all three five-hour profiles at the same release candidate commit.
  Review per-operation latency, recovery, resource trends and shutdowns.
  Keep the validated reports with the revision and executable hash.

## 8. After MVP — file skeletons, call graphs and agent workflows

Start with Python and C++, the two languages covered by the existing OpenCode
fixtures. Deliver a usable skeleton first, then reuse its symbol locations to
root a call graph. [Stage 8.5](#85-plan-searches-and-verify-results-deterministically)
replaces the standalone `file_skeleton` and `call_graph` tools from the earlier
stages with [`symbol_search`](../user/tools.md#plan-a-search).

### 8.1 Extract a file skeleton

- [x] Introduce `file_skeleton` with an explicit grammar and one workspace-relative
  file. Return declarations in source order with kind, name, enclosing declaration,
  compact signature and source range. Use the existing zero-based rows and UTF-8
  byte coordinates. Include enough information to select one overload or nested
  definition in a subsequent request.
- [x] Extract signatures from grammar fields. Cover multiline signatures, return
  types, Python decorators and nested definitions, C++ namespaces, class members,
  templates, declarations and out-of-line definitions. Omit executable bodies and
  docstrings. Bound signature length, entry count and serialized response bytes.
  Surface clipping, unfinished extraction and syntax errors separately.
- [x] Publish strict schemas and route MCP and `treemcp call file_skeleton` through
  the same runner. Compare both results to hand-authored outlines on Windows and
  Linux, including empty files, non-ASCII names and a unique sentinel inside a
  body that must never appear in the response. Measure the serialized result
  with the same tokenizer on short files and files dominated by function bodies.
  [Tool contract](../user/tools.md#outline-a-file) · [Token measurements](testing.md#file-skeleton-token-cost)

### 8.2 Trace callers and callees

- [x] Introduce `call_graph` for a root definition selected by language, path and
  declaration location. Accept the location from a skeleton and check the expected
  qualified name against the current file. Return a diagnostic for a stale or
  ambiguous selection. Allow a known root to be queried directly. Start with
  direct callers or callees at depth one. Accept explicit workspace paths and
  existing traversal filters to bound cross-file lookup.
- [x] Collect definitions and call sites within one request using the existing
  workspace reader. Reuse each file/grammar parse and release all workspace-derived
  data at completion or cancellation. Resolve supported direct calls using lexical
  scope and explicit qualification or imports. Represent ambiguous candidates and
  unresolved sites separately, with the spelling, location and reason. Cover
  overloads, shadowed names, indirect calls and dynamic dispatch. Define which
  edges can be followed in each grammar. [Request-local state](architecture.md#call-graphs)
- [x] Return a directed node/edge list with caller, callee and call-site evidence.
  Add bounded multi-hop traversal for call trees, deduplicate nodes, preserve
  distinct call sites and stop expanding cycles. Choose deterministic ordering
  and documented depth, file, node, edge, response and deadline limits. Report
  scanned scope, truncation and incomplete scans so an empty incoming result can
  be interpreted within the examined files and supported resolution rules.
- [x] Compare MCP and CLI with hand-labelled graphs for both directions, including
  a cross-file chain, unrelated functions with the same name, a diamond, recursion
  and a dynamic call. Assert exact sites and resolution status, fresh results
  after edits/deletion, deterministic limits, ignore rules and cancellation.
  Measure reads, parses, memory and latency for an incoming workspace search.
- [x] Extend the support matrix to C, Rust, JavaScript, TypeScript, TSX, Go and
  Java as their fixtures pass. Expose per-language skeleton and graph support
  through discovery and return an actionable error for unsupported combinations.
  Exercise explicit C/C++ selection for shared headers.
  [Tool contract and grammar rules](../user/tools.md#trace-callers-and-callees) · [Incoming search measurements](testing.md#incoming-call-graph)

### 8.3 Teach the installed skill to choose and combine tools

- [x] Add the decision table below to the shipped skill as each capability becomes
  available. Put worked MCP and equivalent CLI calls in its references. Use the
  advertised capabilities and the configured workspace. Use the CLI fallback on
  connection loss or absent MCP tools as described in the existing guide. Handle
  rejected paths, query diagnostics and partial results in the active transport.
  [Structural-search skill](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md)
  · [MCP examples](../../integrations/opencode-v2/.opencode/skills/structural-search/references/workflows.md)
  · [CLI reference](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md)

| User's question                                                | First action                                                                          | When to take another step                                                                                                                                           |
| -------------------------------------------------------------- | ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| What API does this file expose?                                | Request `symbol_search` with `outline`.                                                                     | Stop once the signatures answer the question. For implementation details, inspect only the chosen declaration with a focused capture or a client read of its range. |
| Where does this syntax pattern occur?                          | Run one `structural_search` with a narrow capture.                                    | If the grammar is uncertain, inspect a shallow `syntax_tree` and check the query with `query_validate`.                                                             |
| Where do several independent patterns occur in the same files? | Send one `batch_search` with shared paths and filters, an ID and grammar per query.   | Inspect each item's diagnostics and completion flags. Split different scopes and retry only the items that need correction.                                         |
| Who calls this method? What does it call?                      | Run `symbol_search` with `callers` or `callees` at depth one.                             | If the root is ambiguous, choose a qualified target or signature. Inspect a reported call site before attributing an ambiguous target.                                   |
| How does execution reach another function?                     | Request a bounded multi-hop graph from the known endpoint, in the relevant direction. | Follow supported edges until the question is answered or the evidence runs out. Widen scope or depth only when a reported boundary affects the answer.              |

- [x] Include an end-to-end example starting with an unfamiliar class, selecting
  one method from its skeleton, then tracing its callers. Pass the returned
  location into the graph request. Keep dependent steps sequential.
  `batch_search` accepts Tree-sitter queries over a shared scope. Outlines and
  graphs share the `symbol_search` schema as of 8.5. Show how to report an incomplete scan,
  unresolved dispatch and zero-based rows in the final answer.
  [Example checks](testing.md#opencode)

### 8.4 Verify tool selection and token cost in OpenCode

- [x] Run the OpenCode 2.1.4 scenarios against a fixed model profile.
  Keep the exact inference profile, runtime, skill and executable revisions
  in a private run manifest.
  [Client scenarios](testing.md#opencode)
- [x] Give the model task-only prompts for every row above, plus ambiguous roots,
  incomplete scans and disabled MCP. Run connected MCP and CLI fallback against
  the same fixtures. Score actual tool names, arguments, order, calls and final
  path/line evidence against acceptable routes and hand-labelled answers. Include
  a case solved with one skeleton, one requiring a batch and one requiring the
  skeleton-to-graph sequence. Reject invented edges and unqualified absence
  claims on partial results.
- [x] Run paired trials on held-out prompts with the current and revised skills
  against the same tools and model. For file-overview tasks also compare with
  reading the full file. Record repeated-run success counts, unnecessary calls,
  full-file reads, latency and model-visible input/output tokens, including tool
  schemas, skill text and results. Publish per-task outcomes and variability.
  Set routing reliability targets from the baseline before evaluating the
  revised skill.
- [x] Accept the new workflow when fixture contracts pass, existing tasks retain
  correctness and correct overview answers on body-heavy files use fewer median
  input tokens than full reads. The revised skill gave 28 correct answers
  and followed 27 accepted routes in 28 trials. Median overview input fell by
  3.3% on MCP and 11.9% on CLI compared with full reads.
  [Paired results](opencode-trials.md)

### 8.5 Plan searches and verify results deterministically

TreeMCP owns the search logic. A portable skill explains how to select a
project, choose an interface and interpret evidence. OpenCode serves as
the test client. The [paired trials](planned-trials.md) measure direct
MCP and a standalone CLI with no server. Both passed the Windows and Linux
checks. In the paired trials 28 of 28 answers were correct, 27 followed
the intended route and total tokens fell by 51.6% compared with 8.4.
The one retry supplied the missing language for a C/C++ header.
The [optional installed-skill check](planned-trials.md#optional-installed-skill-check)
passed 10 of 12 live scenarios at stage 8.5. Two explicit CLI requests with
MCP connected split one inventory into two commands. The [follow-up with
the revised skill](planned-trials.md#follow-up-on-2026-12-18) passed 12 of 12.

#### Implemented search behavior

- [x] Share one request planner between MCP and CLI. Normalize the operation,
  grammar, target, explicit file or directory scope, filters, limits and
  output fields. Reject conflicting or unsupported combinations before
  execution. Expose the same plan through an optional `dryRun` without
  requiring an extra validation call or claiming that files were scanned.
- [x] Start `symbol_search` with built-in templates for the Python definitions
  in the [8.4 tasks](opencode-trials.md#task-contracts). Choose a single
  search or a batch of independent queries with shared scope. For name-only
  results, capture identifiers and locations without function bodies.
- [x] Use the skeleton extractor for outlines. For caller and callee requests, resolve
  a known root directly or select a unique declaration by signature within
  the request. Pass its location internally to the graph. Return bounded
  candidates for ambiguous roots and diagnose stale selections. Never guess
  an overload or silently narrow a directory search to the root file.
- [x] Define a compact result contract for planned searches. Report status,
  requested and scanned scope, limits reached, per-item failures, evidence
  and the next action. Distinguish complete empty results from partial scans,
  clipped output, ambiguous targets, invalid requests, unsupported operations
  and execution failures. State when an absence claim is justified within
  the scanned scope and flag unresolved dispatch even on a complete scan.
- [x] Test plan and result parity across MCP and CLI on Windows and Linux.
  Cover invalid arguments, overloads, partial batches, file limits and
  unresolved calls.

#### Direct interfaces and verification

- [x] Simplify workspace selection without widening access. Preserve the
  editor project root when launched from a subdirectory. Ask when the
  intended project is unclear. Verify the selected root before reading
  files and keep concurrent projects isolated.
- [x] Teach the skill to use direct MCP for a matching project and the
  independent CLI when requested, when MCP is unavailable or when a
  running server serves a different project. Respect permissions on each
  interface. Never retry a denial or a query error through another interface.
- [x] Qualify both interfaces on Windows and Linux without an external
  JavaScript runtime for TreeMCP. Repeat the [paired comparison](testing.md#tool-selection-and-token-cost)
  with fresh prompts. Preserve answer correctness and overview savings.
  Compare route reliability, extra calls, latency and total visible tokens.

### 8.6 Qualify post-MVP runtime limits

- [x] Calibrate admission weights, batch costs and intermediate memory budgets
  for the existing scheduler and the new navigation tools. Follow the
  [performance procedure](search-performance.md#calibrate-admission-and-memory-budgets).
- [x] Implement and qualify the startup-only source-file size option under the
  [size policy](security.md#source-file-size-policy).
- [x] Document and test the Linux isolated reference profile, Windows
  least-privilege guidance and the applicable
  [release acceptance checks](testing.md#post-mvp-acceptance).

[Local evidence](release-evidence.md#stage-86-runtime-limits) covers
the 8 MiB default, the 32 MiB opt-in, scheduling under load and the
[evaluated deployment profiles](security.md#runtime-isolation-policy).

## 9. Simplified structural search

Keep the eight MCP tools from 8.5. Add `node_at` as a `symbol_search`
operation and extend `definitions` in place. Both use the same plan,
direct project check, CLI `search` options, status and evidence contract.
Keep the compact Python defaults. Use the 8.6 startup byte ceiling and
admission costs for files, scopes and requested kinds. Custom queries
retain their existing workspace and validation rules.

### 9.1 Locate syntax nodes

- [x] Implement `node_at` for an explicit grammar, workspace-relative file and
  zero-based UTF-8 byte offset or row and byte column. Return the selected
  named node, its range, type, field name where available and a bounded
  ancestor chain.
- [x] Define behavior for whitespace, punctuation, EOF, invalid coordinates and
  syntax recovery. Add optional bounded child context and text. Distinguish
  output clipping from incomplete work. Publish strict MCP and CLI schemas.
  [Position contract](../user/tools.md#inspect-a-syntax-node)

### 9.2 Search symbols using built-in templates

- [x] Extend the [8.5 planner](#85-plan-searches-and-verify-results-deterministically)
  and `symbol_search` to the remaining grammars and symbol kinds. Support
  exact literal name filtering before limits and opt-in signature detail.
  Return compact names, qualification where supported, signatures and
  source ranges. Reuse existing workspace traversal and filters.
- [x] Provide versioned, built-in templates and a per-grammar kind matrix. Cover
  common declarations (functions, methods, classes, types, variables and imports)
  where the grammar supports them. Document naming and qualification rules.
  Reject unsupported combinations and bind search criteria safely.
- [x] Reuse the structural-search engine and request-local parsing. Apply
  deterministic limits, ordering and diagnostics. Advertise support through
  discovery. Document the limits of syntactic matching.
  [Kind matrix and examples](../user/tools.md#find-definitions-by-name)

### 9.3 Verify and integrate

- [x] Add independent fixtures for all nine supported grammars. Verify positions,
  filters, freshness, clipping, cancellation and MCP/CLI parity.
- [x] Extend the structural-search skill and CLI reference with node lookup
  after a location-based search and symbol lookup before custom Tree-sitter
  queries. Include unsupported grammar and partial-result cases.
- [x] Benchmark latency, memory, read/parse counts and model-visible token cost.
  Run task-only scenarios against the same baseline and qualify the stage
  using the [acceptance gates](testing.md#post-mvp-acceptance).

[Stage 9 verification](symbol-trials.md) covers the Windows and Linux
suites, runtime measurements and paired OpenCode trials. The candidate
returned 20 correct answers and followed 17 accepted routes in 20 trials.
The 8.6 baseline scored 16 and nine respectively. Reported tokens fell
42.9% across these tasks.

## 10. Source analysis and query diagnostics

Keep the eight-tool catalog. The original `file_metrics` proposal fits
`symbol_search` as operation `metrics`. It shares discovery, project checks,
CLI options, traversal and status reporting with stage 9. The proposed
`query_explain` fits `query_validate` as an optional `explain` flag.
Default validation replies stay unchanged. Both extensions use the
stage 8.6 query, file and scoped admission classes.

### 10.1 Measure source complexity

- [x] Implement [source metrics](../user/tools.md#measure-source-code) for
  a single file and a bounded scope. Return total, blank, code and comment
  line counts, declaration counts, syntax diagnostics, function sizes,
  nesting and grammar-supported complexity measures. Support optional
  per-function detail within response limits.
- [x] Define exact counting rules, including comments mixed with code, line
  endings, empty files, syntax errors and unsupported metrics. Document
  grammar-specific complexity rules and distinguish missing values from zero.
- [x] Reuse workspace traversal and parsing, report scope and completeness, and
  bound per-file detail and aggregation. Publish MCP and CLI schemas.

### 10.2 Explain structural queries

- [x] Add [static explanations](../user/tools.md#explain-a-query) to
  `query_validate` with `explain: true` using the existing compiler.
  Report pattern count, capture metadata, supported predicates, relevant
  diagnostics and deterministic warnings for broad or potentially expensive
  patterns. Do not require a source file or execute the query in this tool.
- [x] Document which warnings are heuristic and which conditions are enforced
  by the query contract. Keep validation results consistent across
  both modes and bound diagnostic and metadata output.

### 10.3 Verify and integrate

- [x] Add hand-calculated metric fixtures and query explanation fixtures for
  supported grammar/metric combinations. Verify MCP/CLI parity, deterministic
  output and existing validation behavior.
- [x] Extend the structural-search skill and CLI reference with metrics-driven
  code review and query diagnostics. Explain when validation alone suffices.
- [x] Benchmark scoped metrics and explanation overhead, verify resource budgets
  and run the OpenCode routing/token scenarios. Qualify the stage using the
  [acceptance gates](testing.md#post-mvp-acceptance).

[Stage 10 verification](analysis-trials.md) covers all nine grammars, the
runtime budgets and paired OpenCode tasks. Correct answers rose from
17 to 24 and accepted routes from 11 to 23 in 24 trials. Reported token
use fell 12.0% overall, with most savings on scoped line counts.

## Shared requirements for stages 11–15

The checkboxes here track the [shared checks](testing.md#shared-checks-for-stages-1115)
and their [initial results](shared-trials.md). Stages 11–15 each have
separate verification records below. Repeat these checks and the
[post-MVP checks](testing.md#post-mvp-acceptance) for each stage with its
own fixtures before marking it complete. The [user guide](../user/tools.md)
and runtime discovery describe the shipped API.

- [x] Keep the eight MCP tools and one native planner. Add built-in searches
  as `symbol_search` operations or options. Share argument validation,
  `dryRun`, normalized plans, evidence, limits and diagnostics with
  `treemcp search` and `treemcp call symbol_search`. Preserve existing defaults.
  Advertise supported operations and kinds through `languages`. Reject
  unsupported combinations before opening files.
- [x] Keep the editor project root, read-only workspace, ignore policy and
  deterministic traversal. Every new operation or option must preserve the
  [read-only contract](protocol.md#read-only-tools) of its tool. Exercise it
  in the read-only trace. Share reads and parses within a request. Retain
  no source or index across requests. Bound work, memory and serialized
  evidence. Check cancellation, deadlines and fresh results after edits.
  Preserve zero-based UTF-8 byte ranges and distinguish incomplete analysis
  from clipped output. Allow absence claims only for a complete empty search
  within its stated scope and supported semantics.
- [x] Update schemas, CLI help, examples, the [portable skill](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md)
  and both [MCP](../../integrations/opencode-v2/.opencode/skills/structural-search/references/workflows.md)
  and [CLI](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md)
  references as each capability ships. Exercise the installed package on
  Windows and Linux. Keep low-level Tree-sitter searches available for
  patterns outside the built-in operations.

### Local model acceptance for every stage

- [x] Before changing the skill, define tasks, hand-labelled answers and the
  shortest valid sequence of calls for each task and transport. Include the
  required operation, arguments, evidence and stopping condition. Allow
  equally efficient alternatives. Give the model the task and project
  context without naming the intended tool. Include held-out phrasings.
- [x] Use OpenCode as a test client with a local tool-capable model. Compare
  baseline and candidate in fresh sessions with the same model and settings.
  Test direct MCP, standalone CLI, explicit CLI with MCP connected, a
  mismatched root and denied access. Verify the actual tool calls, exit
  status, structured results and final answer independently. Check nested
  working directories, ambiguity, incomplete scans and clipping.
- [x] Apply the [paired trial procedure](testing.md#tool-selection-and-token-cost).
  Require a correct answer on an accepted route for every new task on both
  transports and no regression in the existing answer or route counts.
  A correct answer obtained through unnecessary reads, repeated searches or
  a forbidden fallback fails the route check. Fix the planner, discoverability
  or skill where the failure originates. Rerun failed cases and fresh
  variants before closing the stage.
- [x] Record successes and attempts per task, extra calls, full-file reads,
  latency and model-visible tokens including schemas, instructions and
  results. Publish sanitized outcomes and limitations. Keep local settings,
  machine paths and raw transcripts outside project documentation.

## 11. Add seven grammars and qualify all sixteen

[Stage 11 verification](grammar-trials.md) records test coverage, runtime costs
and local model results. The [language reference](../user/tools.md) describes
the supported syntax and limits of each grammar.

All seven grammars passed their language tasks on both transports.
The [combined check](grammar-trials.md#denied-cli-follow-up) passed
with 32 correct answers and 31 accepted routes across 32 paired tasks.
The original 30-task comparison alone failed the denied-access check.
The client sometimes read source when asked to use only an unavailable
CLI. Enforce access restrictions with [client permissions](../user/opencode.md).

### 11.1 Integrate the parsers

- [x] Pin each grammar, scanner, license and source hash under the
  [dependency policy](dependencies.md). Verify Tree-sitter ABI compatibility,
  offline builds, package notices and runtime isolation on both platforms.
  Measure binary size, startup, parse time and peak memory before and after.
- [x] Register language IDs and extensions consistently in discovery, CLI
  inference, directory selection and batch search. Preserve explicit grammar
  selection for ambiguous paths. Check every extension with positive and
  negative scoped searches. Replace any negative test using a newly
  supported language with a genuinely unknown ID.
- [x] For each grammar, document the supported definition kinds, name and
  owner rules, imports, callable bodies, decisions counted in `metrics` and
  boundaries of call resolution. Exercise `syntax_tree`, `query_validate`
  with and without explanation, `structural_search`, `batch_search` and all
  six existing `symbol_search` operations. Validate the expected limitations
  of constructs that need runtime or compiler information.

### 11.2 Implement and test each language

Each item includes extraction, navigation, metrics, matching CLI and MCP
results and local model tasks. These are the minimum language-specific cases.

- [x] **Ruby** (`ruby`, `.rb`). Test nested modules and classes, reopened
  classes, instance and singleton methods, predicate and setter names,
  blocks, `require` and `require_relative`. Separate dynamic dispatch from
  direct calls.
- [x] **Kotlin** (`kotlin`, `.kt`, `.kts`). Test packages, import aliases,
  top-level and extension functions, objects, companion members, data
  classes, constructors, overloads, nullable receivers and script bodies.
- [x] **Swift** (`swift`, `.swift`). Test structs, classes, protocols,
  extensions, initializers, argument labels, overloads, generic and async
  functions, imports and closure boundaries.
- [x] **PHP** (`php`, `.php`). Test mixed markup and PHP, namespaces, grouped
  `use` aliases, traits, interfaces, static and instance methods, anonymous
  functions and dynamic calls. Define behavior for snippets without tags.
- [x] **Haskell** (`haskell`, `.hs`). Test modules, qualified imports, data
  and type declarations, signatures, multiple equations, guards, local
  `let` and `where` bindings and infix operators. Define how equations
  contribute to one function's ranges and metrics.
- [x] **Zig** (`zig`, `.zig`). Test `pub fn`, container declarations,
  functions in structs, `@import`, `comptime`, error handling and test blocks.
  Distinguish built-ins and indirect calls from resolved functions.
- [x] **C#** (`csharp`, `.cs`). Test block and file-scoped namespaces,
  `using` aliases, partial classes, records, properties and accessors,
  constructors, overloaded and generic methods, local functions and async
  calls. Keep overloads distinct across files.

### 11.3 Verify coverage and tool selection

- [x] Extend the shared fixture matrices, query fuzz seeds and package checks.
  Hand-label names, signatures, parent indices, spelling and declaration
  ranges, exact call sites and complexity. Include Unicode, CRLF, empty
  files, errors followed by valid declarations, edits, deletion, duplicate
  names, unsupported kinds and resource limits. Run existing languages
  alongside the new ones to catch changes in extension selection.
- [x] Teach the skill when to infer a grammar, when to supply it explicitly
  and when discovery is needed. On each new language verify a name lookup,
  a file overview, a call question and a metric question without preliminary
  reads. Use a custom query for a construct outside the advertised kinds.

## 12. Find related tests and assess change impact

The [search reference](../user/tools.md#find-related-tests) describes the
supported test syntax and the limits of static paths. [Stage 12 verification](impact-trials.md)
covers all sixteen grammars. Both the answer and the route passed for all
12 new tasks and all 30 shared controls on the candidate.

- [x] Extend `callers` with optional impact details. Reuse `file`, `scope`,
  `target`, `signature` or `startByte`, `depth` and existing graph budgets.
  Return direct and transitive callers with minimum hop counts, an example
  shortest path through the returned edges and affected files. Keep each
  call site and expand a definition once, including cycles and diamonds.
- [x] Add a `tests` operation using the same root selection and reverse
  traversal. Search production and test files in the requested scope before
  filtering test candidates. Recognize documented language-specific test
  functions, attributes, annotations, test blocks and framework callbacks.
  Report the test location, path to the target and reason for selection.
  Distinguish direct calls, paths through helpers and weaker name or file
  hints. Keep unresolved or ambiguous sites out of confirmed paths.
- [x] Accept explicit changed declaration locations or caller-supplied
  changed ranges for a bounded impact request. Match ranges to enclosing
  declarations. Report unmapped or stale locations, including deleted code
  absent from current files. Leave version control and test execution to
  the client. Do not infer runtime coverage or safety from an empty graph.
- [x] Test homonyms, aliases, unused imports, unrelated tests in matching
  files, test helpers, anonymous callbacks, recursion, ignored tests,
  repeated changes and budget exhaustion. Check both missed tests and
  false positives against hand-labelled candidates.
- [x] Teach and verify three routes on the local model. Use ordinary
  `callers` for direct callers, `tests` for related tests and one bounded
  impact request for a change review. Require evidence for every confirmed
  path and an explicit qualification for incomplete scans.

## 13. Read selected declarations and group file requests

The [search reference](../user/tools.md#read-a-declaration) covers single
and grouped selections. [Stage 13 verification](source-trials.md) covers
all sixteen grammars, the shared work and output limits, and the local
model trials. The final candidate answered all 20 new questions correctly
and followed 19 accepted routes. The nested control asking for separate
searches took three extra calls. All 30 shared controls passed both checks.

- [x] Add `source` to `symbol_search`. Select a named declaration by
  `file` and `target`, with optional kind, signature or declaration
  `startByte`. Reuse the selection rules of the graph where applicable.
  Support classes, types and other advertised declarations as well as
  functions. Return bounded candidates on ambiguity and report stale
  selections after edits. Never choose the first overload by default.
- [x] Return the path, qualified name, full declaration range and source
  slice, including applicable decorators, attributes and template headers.
  Bound text by bytes, preserve UTF-8 boundaries and original line endings,
  and identify the returned range and clipping. Keep bodies out of ordinary
  definitions and outlines. Keep `node_at` for syntax at a position.
- [x] Extend the [ordered outline form](../user/tools.md#outline-several-files)
  to `source`. Add a declaration selector to each independent item.
  Preserve the existing ID, file and optional grammar rules, the exclusion
  of conflicting single-item arguments and the CLI JSON form. Keep
  `batch_search` for independent Tree-sitter patterns over shared paths.
- [x] Validate the envelope before reads. Isolate item failures, preserve
  input order and identify skipped or clipped items under shared limits.
  Read each unique file once and parse once per file and grammar. Test
  duplicates, shared headers, invalid and denied paths, stale overloads,
  Unicode clipping, large bodies, cancellation and partial success.
- [x] Teach the skill to choose `outline` for signatures, `source` for a
  requested implementation and the ordered form for independent selections.
  Verify that a known target needs one search and that dependent choices
  wait for the previous answer. Compare calls and tokens with full-file
  reads and separate requests on the local model.

## 14. Filter declarations, explain metrics and inspect documentation

The [search reference](../user/tools.md#find-definitions-by-name)
covers declaration filters, identifier roles, decision counts and
documentation. [Stage 14 verification](inspection-trials.md) records
all sixteen grammars and the local paired runs. The final skill passed
both checks on all 20 original questions, four fresh owner questions
and 30 shared controls. An earlier version broadened one nested lookup
to the project after a path error.

- [x] Extend `definitions` with explicit owner, qualified-name and prefix
  filters. Preserve literal case-sensitive `name` by default. Define valid
  combinations, qualification separators and support per kind. Apply all
  filters before display limits. Test overloads, nested names, punctuation,
  same-name owners and matches beyond the unfiltered output budget.
- [x] Add `references` for syntax-based occurrences of an identifier in a
  file or scope. Return path, spelling range, enclosing declaration where
  available and role such as definition, import, call, member access or
  value use. Keep name matches distinct from uses resolved to a known
  declaration. Test aliases, shadowing, strings, comments and unrelated
  homonyms. Preserve `callers` for confirmed incoming calls.
- [x] Extend `metrics` with optional thresholds for function detail and a
  breakdown by decision kind. Keep aggregate counts over all scanned code.
  The base score plus the breakdown must equal the documented complexity.
  Check nested functions, ties, exact threshold boundaries and consistency
  under clipping. Preserve existing scores and default response size.
- [x] Add opt-in documentation information to `outline` and `definitions`.
  Specify per-grammar attachment rules for comments, attributes and
  docstrings. Support filtering for missing documentation. Distinguish
  missing, unsupported and incomplete evidence. Bound summary text, report
  its source range and omit it by default. Test unrelated comments,
  decorators, blank lines, literal strings and truncation.
- [x] Update and qualify the skill with paired tasks that distinguish
  finding a declaration, locating all name uses, tracing actual calls,
  reviewing complex functions and finding undocumented APIs. Check that
  narrow questions avoid project-wide scans and body reads. Measure
  extra extraction cost with optional detail both enabled and disabled.

## 15. Map repositories and trace module dependencies

The [repository map](../user/tools.md#map-a-repository) and
[module searches](../user/tools.md#trace-module-dependencies) support
all sixteen grammars through MCP and CLI.
[Stage 15 verification](repository-trials.md) records the inventories,
resource measurements and paired sessions. Correct answers on accepted
routes rose from 4 to 19 of 20. The missed CLI overview broadened the
scope. The follow-up also records a missed file budget. All 30 shared
controls passed after clarifying the directory for line counts.

- [x] Add `dependencies` to `symbol_search` for direct imports, reverse
  dependencies and bounded paths between modules. Accept a file, scope,
  direction and depth. Reuse the import and export rules of the graph.
  Report the source path, import spelling and range, destination when
  resolved and evidence for each step. Distinguish external, ambiguous,
  type-only, side-effect and unresolved imports. Keep file dependencies
  separate from function calls.
- [x] Add a compact `repository_map` operation over a bounded scope. Report
  languages, file and declaration counts, principal directories, candidate
  entry points and frequently referenced modules with supporting locations.
  Document the ranking criteria, tie-breaks and limits. Label static counts
  and inferred entry points explicitly. Preserve totals when lists are
  truncated and explain omitted files when scanning is incomplete.
- [x] Define mixed-language discovery, including shared headers, explicit
  grammar restrictions and files with no supported grammar. Count each file
  once. Reuse request-local parsing and bounded aggregation. Never invoke
  a build, package manager, Git or network resolver to complete a graph.
  Measure resource use on small, large, sparse and densely connected projects.
- [x] Verify exact nodes and edges on multi-directory fixtures with cycles,
  duplicate basenames, aliases, re-exports, ignored files and missing targets.
  Cover projects without imports, overlapping paths, limited depth and
  changes between calls. Compare counts with independent inventories.
- [x] Teach the skill to start unfamiliar-project questions with one map,
  follow a requested module relationship with `dependencies` and use
  `outline` or `callers` directly for known files or functions. Run local
  model tasks for onboarding, dependency tracing and narrow lookups.
  Compare answer quality, unnecessary file reads and total tokens with
  the previous stage. Verify that partial maps cannot justify absence claims.

## 16. Harden dependencies and release verification

Keep the [runtime security model](security.md) and
[package audit](dependencies.md#reference-package-audit) in scope on both
platforms. Review security fixes independently of performance improvements.
See the [stage 16 verification report](hardening.md) for the local results,
reproduction conditions, advisory review and remaining limitations.

- [x] Move both reference kits to a supported Qt release. Check the actual
  PCRE2 revision and security backports in each binary, refresh the Linux
  ICU libraries and review zlib and the compiler runtimes. Update CI,
  package checks, notices and the supported platform matrix together.
- [x] Pin the Qt downloader, its transitive dependencies and downloaded
  toolchain archives to independently reviewed hashes. Reproduce the
  package from a clean runner and reject modified inputs before use.
- [x] Represent embedded libraries such as PCRE2 and bundled zlib explicitly
  in CycloneDX. Record versions, package identifiers, provider links and
  patches. Compare upstream security notices with the APIs exposed by the
  shipped binaries. Check the vendored sources against their upstream commits
  and allow only documented local changes.
- [x] Account for external scanner allocations in the parse budget. Check
  allocator hooks and direct allocations across all sixteen grammars,
  including cancellation, allocation failure and concurrent parses.
  Document remaining exclusions and qualify process limits independently.
- [x] Protect the installer download itself with a separately authenticated
  version and digest. Exercise signing key backup, recovery and rotation,
  including revocation of a compromised key and upgrades from older releases.
- [x] Recheck process traces for MCP and CLI after each dependency change.
  Cover all grammars, filename filters, child processes, network access,
  persistent writes and executable memory. Document the effect of network
  filesystems and client-side data handling. Measure filter performance
  with the Qt regex interpreter on both platforms.

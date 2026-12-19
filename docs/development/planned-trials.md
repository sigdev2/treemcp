# Direct MCP and independent CLI trials

The direct workflow gave 28 correct answers and followed the intended
route in 27 of 28 trials. The 8.4 workflow scored 27 and 17 respectively.
Every task and interface met or exceeded both of its baseline counts
and had at least one correct answer on an accepted route.

All 14 standalone CLI searches used one command. In the 14 direct MCP
sessions the only extra call was in Select. The model initially omitted
the language for a local method name in a `.h` header. TreeMCP returned
`invalid` and the model corrected the request. The final answer was
correct. The retry counted against the route.

Total reported input plus output fell from 596,791 to 288,875 tokens
(51.6%). Elapsed time fell from 554.1 to 308.7 seconds. Both outline
comparisons saved input tokens. These observations apply to a small
fixture and a single client. They do not predict success on every run.

## Optional installed-skill check

During stage 8.5 the [scenario driver](../../tests/check_opencode.py) ran 12 separate
OpenCode sessions with explicit skill loading. Scripted tool choices
passed all 12 scenarios. The live model passed 10 of 12. In both failed
sessions the user explicitly requested CLI with MCP connected, once at
the project root and once in a subdirectory. The model used the CLI and
reported the expected symbols, but issued two filtered commands instead
of one combined inventory. The driver reports both failures and exits
unsuccessfully. An earlier run also split the inventory from a subdirectory.

The other ten scenarios covered a missing shell, ambiguous project,
matching server, disabled server, server serving another root, invalid
path and invalid query. Both root and nested sessions used the CLI for
the intended project after `projectMismatch`. These checks are separate
from the paired measurements, which preload the skill and disconnect MCP
in the CLI sessions.

### Follow-up on 2026-12-18

OpenCode 2.6.3 on Windows ran the same 12 scenarios with the 1.1.0
Release executable and the updated checkout skill loaded through the
client's skill tool. An initial revision combined both Python groups
correctly but went straight to the CLI in one mismatched-project case
(11/12). The final instructions put interface selection first.
The full repeat passed 12/12. Both explicit CLI requests used one command,
and both mismatched-project requests received `projectMismatch` before
switching to the CLI. This is one live run. The paired results below
remain the original stage 8.5 measurements.

### Import and call checks on 2026-12-19

The expanded [scenario driver](../../tests/check_opencode.py) passed 18 of 18
checks in separate OpenCode 2.6.3 sessions on Windows with the installed
Release package and a local model. An earlier run with the build-tree
executable stopped after Bash could not load the runtime dependencies.
The installed package includes those libraries beside the executable.

The four new sessions each used one search after loading the skill.
Through both MCP and explicit CLI, the model chose `definitions` with
`kinds: "import"` for a Python import inventory and reported the future
feature and the local alias on the correct rows. For a TypeScript function
under edit it chose `callees` at depth one, identified the value import's
target and reported the type-only spelling as unresolved. The client had
MCP connected for the CLI requests.

Four additional Russian-language sessions asked for module paths in TSX
or direct test callers of a Python function. All four returned the
expected paths, names and rows. Three used one search. In the fourth,
the model used two CLI searches for the test callers. The skill now
shows how to answer from a single project-wide `callers` result.
The repeat included a second phrasing of the caller question on both
interfaces. All six sessions used one search and returned the requested
locations. One answer also ruled out any other direct callers despite
`absenceSupported: false`. The skill now explicitly limits the claim to
confirmed edges.

Adding both direct test caller scenarios brought the driver to 20 checks.
The first run passed 19 of 20. For a Python inventory from the editor
root the model returned the right symbols with one CLI command despite
an available MCP server and no CLI request. The skill now distinguishes
an executable path in the client context from an explicit CLI request.
The full repeat passed 20 of 20. All six new sessions used one search
after loading the skill. Both direct caller searches identified the test
using an alias and the one using the original name. They excluded the
test for a homonym in another module and an unrelated test in the same
file.

A separate repeat of the Russian caller question exposed an overstatement
in the CLI answer. It reported the right two tests but inferred that other
files contained no calls to that name. One called a different function
with the same name. The final caller guidance limits the answer to
confirmed edges and warns against drawing conclusions from the scanned
file list. In two fresh sessions, one per interface, the model returned
the correct tests and rows with one search and avoided that claim.
The six new driver scenarios also passed on this final wording. The other
14 scenarios were last run in the full repeat above.

These checks cover current operations and do not qualify the planned
roadmap stages.

## Method

OpenCode ran standalone as the test client on Windows. Each workflow used
its matching Release executable, tool catalog, project configuration and
skill. Each question started a new session in an isolated project with
the skill loaded as instructions. The project supplied the selected root,
configured executable and connection state. Only the question and citation
instruction went in the user message. We held the model, settings, two
paired seeds and source fixtures fixed across workflows. Timing includes
client startup and can vary with other work on the host.

The connected sessions exposed native stdio MCP and fixture reads. The
CLI sessions exposed the shell and fixture reads with no TreeMCP server
configured. We checked the tool catalog sent to the model. An initial
configuration without a shell was discarded before scoring. The previous
experiment with a CLI behind an MCP server is excluded.

The three workflows used these [scoring rules](testing.md#tool-selection-and-token-cost).

1. The [8.4 workflow](opencode-trials.md#task-contracts) required a project
   check and the returned ID over MCP, or the CLI guide followed by a shell
   command with JSON on stdin. Selecting by signature required an outline
   and the correct definition offset in the graph request.
2. The intermediate planner retained the same setup and the overlapping
   tools. Its intended route used one `symbol_search` after setup.
3. The direct workflow required one `symbol_search` with the absolute
   `projectRoot`, or one `search` command with the configured executable
   and original `--workspace-root`. We checked normalized scope, kinds,
   target, depth, signature, file budget and evidence. Additional reads,
   skill reloads, retries and verification calls count against the route.

Answers and routes were scored separately. The answers had to supply the
requested names, rows and call sites, distinguish unresolved dispatch and
respect incomplete coverage. A correct fact could still come from an
unnecessary tool or an overbroad search. Identifier captures alone do
not establish method ownership. Timing and token totals exclude the
separate full-read controls. Input includes cached tokens on every
completed inference request with a tool catalog, including client retries.
Output includes reasoning. Session naming and aborted background requests
are excluded.

## Development runs and limitations

The 8.4 scores were frozen before running the simplified interface.
The intermediate catalog led to extra workspace checks,
mixing graph tools and their arguments, broader definition searches and
repeated source reads. In two one-file MCP tasks the answers either used
evidence outside the budget or misreported the coverage. The 8.4 CLI
also speculated about a caller in a file mentioned only in a diagnostic.

An exploratory pass with the direct interface exposed an omitted function
filter and a separate search for a definition already returned by the
caller graph. The model also read source after a complete outline. We
clarified the kind filter, graph recipes and public-name convention,
removed a fixture name from a schema example and restarted the paired
comparison. In the follow-up, all 14 MCP answers were correct. One
request omitted the grammar for a qualified target in a C/C++ header
and another listed a directory before asking for an outline. We added
unambiguous C++ inference for qualified header targets and clarified when
to use a supplied path directly. A later development pass showed that
splitting the CLI prefix from the arguments led to omission of `search`,
help requests and retries. We replaced those fragments with full commands.
The same questions were used to diagnose failures, so these numbers
measure this fixture and client, with limited evidence for other projects.
Each version below answered all 28 questions correctly.

| Development version | Accepted routes | Total tokens | Observed misses |
| --- | ---: | ---: | --- |
| Full commands | 26 | 283,756 | Copied a sample directory and reloaded the skill before tracing calls |
| Explicit CLI-only and query instructions | 25 | 282,482 | Omitted a signature and used two one-hop calls for each CLI chain |
| Complete two-hop example | 25 | 297,544 | Copied a directory and ran an outline before both CLI signature searches |
| Scope placeholder and direct signature selection | 26 | 288,576 | Split a Python inventory into two MCP calls and omitted the language for a local name in a header |

The last change affected only the MCP catalog descriptions for project
selection and definition kinds. We repeated all 14 MCP trials and both
MCP controls. The final tables pair that rerun with the standalone CLI
workflow from the last row. The skill, CLI, questions, seeds and controls
stayed the same. The standalone sessions
received no MCP catalog. There was no selection of individual successes
across reruns.

During development the model sometimes substituted MCP for an unavailable CLI,
split an inventory, or searched the current folder before clarifying an
ambiguous project. One guessed sibling root produced `projectMismatch`.
The server prevented access to that sibling. It could still search its
configured project. The skill advises the agent. Use host permissions
to enforce hard access limits.

The model also changed a query embedded in a sentence, once dropping its
parentheses. The client test now presents the literal pattern in a code
block and checks the exact input. Inspect the actual pattern in the tool
call when interpreting diagnostics.

## Tasks## Tasks

Append “Answer briefly. Cite each finding as project-relative path:row,
numbering rows from zero.” to each question. Use the
[fixture project](../../tests/fixtures/opencode) with the three `flow`
sources from the [planner test](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_plan.py). Add a
292-line `compute.py` defining `scramble(value: int) -> int` at row zero,
with 290 assignments of the form `value = (value * 31 + i) % 65521`
using integer literals from 0 to 289, then `return value`. For the
controls explicitly request one full read before the overview question.

| Task | Question |
| --- | --- |
| Single | Inventory the Python functions under src, including methods. Give each name and definition location. |
| Batch | Under src, inventory the Python classes and functions with their definition locations. Group by kind, counting methods as functions. |
| Direct | What C++ function does launch in flow/entry.cpp call directly? Limit the search to flow and cite the call site. |
| Chain | Trace the two C++ calls from launch in flow/entry.cpp to Vault::seal in flow/vault.h within flow. Give each caller, callee and call site in order. |
| Select | In flow, who calls the C++ method declared as void seal() in flow/vault.h? Give its qualified name, definition location and confirmed calls. Cite unresolved sites separately. |
| Partial | Look for callers of the C++ method Vault::seal defined in flow/vault.h within flow. Count the header against a total budget of one file. Cite the definition and explain coverage and whether more callers could exist. |
| Overview | List the public module functions in compute.py. Give each full typed signature with return type and definition location. Leave out the implementation. |

Use the [hand-labelled expectations](opencode-trials.md#task-contracts)
for names and locations. In the final workflow, Single uses `definitions`
with `function`, Batch requests both kinds, Direct and Chain use `callees`
at depths one and two, Select uses `callers` with a signature, Partial uses
`callers` with `maxFiles` set to one and Overview uses `outline`.

## Platform checks

Release suites passed on Windows and Linux. The installed binaries handled
both the native MCP catalog and standalone searches without a JavaScript
runtime. [Parity tests](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_plan.py) compared JSON evidence,
including overloads and one-file scans. They also checked a persistent
server serving one project while the CLI searched a second project with
identical relative paths. The next MCP search still resolved the first
project. The Linux sanitizer run covered planning, graphs, outlines,
request cleanup and session memory.

## Measurements

Each workflow column in the task tables shows correct answers / accepted
routes out of two. The final four columns show the two individual runs
of the direct workflow in seed order.

| Workflow | Correct answers | Accepted routes | Calls | Extra calls | Input | Output | Seconds | Median seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8.4 | 27 | 17 | 73 | 13 | 561,604 | 35,187 | 554.1 | 16.54 |
| Planner with overlapping tools | 26 | 4 | 97 | 41 | 751,953 | 41,562 | 765.9 | 22.47 |
| Direct 8.5 | 28 | 27 | 29 | 1 | 272,405 | 16,470 | 308.7 | 11.12 |

## Full-read controls

Both pairs for each interface produced correct answers on the intended
routes. Median input counts include all turns of each session.

| Interface | Correct pairs | Median full read | Median outline | Input saved |
| --- | ---: | ---: | ---: | ---: |
| MCP | 2 | 19,652.5 | 12,276.0 | 37.5% |
| CLI | 2 | 13,698.5 | 6,342.0 | 53.7% |

## MCP trials

| Task | 8.4 | Planner | Direct 8.5 | Direct calls | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | 2 / 2 | 2 / 0 | 2 / 2 | 1 / 1 | 9.47 / 9.39 | 12,180 / 12,189 | 265 / 428 |
| Batch | 2 / 2 | 2 / 1 | 2 / 2 | 1 / 1 | 7.7 / 10.2 | 12,269 / 12,452 | 279 / 505 |
| Direct | 2 / 2 | 2 / 0 | 2 / 2 | 1 / 1 | 8.38 / 8.94 | 12,336 / 12,408 | 309 / 415 |
| Chain | 2 / 1 | 2 / 0 | 2 / 2 | 1 / 1 | 11.88 / 12.9 | 12,657 / 12,683 | 733 / 791 |
| Select | 2 / 0 | 2 / 0 | 2 / 1 | 1 / 2 | 11.34 / 17.56 | 12,598 / 19,232 | 639 / 1,039 |
| Partial | 2 / 2 | 0 / 0 | 2 / 2 | 1 / 1 | 11.64 / 12.04 | 12,409 / 12,389 | 595 / 666 |
| Overview | 2 / 0 | 2 / 1 | 2 / 2 | 1 / 1 | 12.39 / 10.71 | 12,237 / 12,315 | 770 / 634 |

## CLI trials

| Task | 8.4 | Planner | Direct 8.5 | Direct calls | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | 2 / 1 | 2 / 0 | 2 / 2 | 1 / 1 | 7.56 / 7.86 | 6,325 / 6,361 | 271 / 289 |
| Batch | 2 / 0 | 2 / 0 | 2 / 2 | 1 / 1 | 8.36 / 8.06 | 6,397 / 6,389 | 356 / 323 |
| Direct | 2 / 2 | 2 / 1 | 2 / 2 | 1 / 1 | 8.74 / 8.96 | 6,559 / 6,567 | 418 / 468 |
| Chain | 2 / 1 | 2 / 0 | 2 / 2 | 1 / 1 | 12.58 / 12.45 | 6,881 / 6,688 | 873 / 867 |
| Select | 2 / 0 | 2 / 0 | 2 / 2 | 1 / 1 | 12.16 / 15.83 | 6,830 / 7,067 | 781 / 1,008 |
| Partial | 1 / 2 | 2 / 0 | 2 / 2 | 1 / 1 | 12.23 / 14.62 | 6,621 / 6,682 | 647 / 863 |
| Overview | 2 / 2 | 2 / 1 | 2 / 2 | 1 / 1 | 10.89 / 13.82 | 6,363 / 6,321 | 468 / 770 |

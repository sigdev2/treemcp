# Stage 9 verification

Windows and Linux passed their Debug and Release suites (30 and 33
tests per configuration). Linux ASan/UBSan passed 35 tests, including
allocation cleanup after both new operations. The client comparison
gave 20 correct answers in 20 trials, up from 16, and 17 accepted
routes, up from nine.

## Workload and resource checks

The [stage 9 workload](testing.md#position-and-definition-searches) ran
on Windows and Linux under WSL2 on 2026-12-18. Each Release server ran a
warm-up and five measured rounds. Times are median milliseconds through
receipt and decoding of the MCP reply. Peak resident memory in MiB covers
the entire mixed workload including warm-up. Other builds and local model
trials overlapped, so these observations cannot set release thresholds.

| System | Workers | Node | Definitions | Peak MiB | Short request p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 2.48 | 68.79 | 16.0 | 100.65 |
| Windows | 2 | 4.26 | 107.94 | 19.9 | 4.53 |
| Windows | 4 | 3.22 | 108.58 | 20.9 | 4.12 |
| Windows | 8 | 4.14 | 109.60 | 29.1 | 4.24 |
| WSL2 | 1 | 2.61 | 88.83 | 16.8 | 81.20 |
| WSL2 | 2 | 1.49 | 53.11 | 21.8 | 2.75 |
| WSL2 | 4 | 1.31 | 47.44 | 26.8 | 1.81 |
| WSL2 | 8 | 1.41 | 48.06 | 37.6 | 2.03 |

Each server returned stable results across worker counts, rejected four
excess requests during each overload cycle and recovered after cancellation.
Short calls stayed within the 200 ms p95 limit. Both operations use a single
worker. A separate instrumented Linux run verified the read and parse counts.

| Case | Reads | Parses | Wire bytes |
| --- | ---: | ---: | ---: |
| Identifier at byte 4 of one Python file | 1 | 1 | 1,960 |
| Five kinds with signatures over a directory and one overlapping file | 32 | 32 | 24,704 |

The [grammar fixtures](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_symbols.py) compare spelling,
field, range and signature evidence with hand-written expectations. They
also exercise a late match beyond 1,024 declarations, a clipped 160 KiB
result, UTF-8 boundary errors, deep nesting, partial scans and fresh edits.
The MCP Python SDK 1.26.0 validated the catalog and examples in both
workspace modes. Both process traces saw nine fixture reads, 18 protocol
writes and no filesystem mutations, child processes or network operations.
The installed Linux reference profile passed both new searches, the dense
parser refusal and the separate containment probe.

## Task-only client comparison

Compare the Windows Release build at `9286d8e` with the working tree.
Use the [paired procedure](testing.md#tool-selection-and-token-cost),
two fixed seeds, fresh OpenCode sessions, the corresponding skill and
catalog, direct MCP or an independent shell with MCP disabled. Preload the
skill as instructions. Allow file reads in both modes. Request brief answers
and project-relative path and zero-based row citations. Each client sees
only the task and citation convention in the user message.

Start with [the OpenCode fixture](../../tests/fixtures/opencode). Add
the three `flow` files from [the planner test](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_plan.py).
Add `compute.py` with one function, `def scramble(value: int) -> int:`,
290 indented lines of `value = (value * 31 + i) % 65521` substituting the
decimal integers 0 through 289 for `i`, then an indented `return value`.

| Task | Expected evidence | Accepted candidate route |
| --- | --- | --- |
| Identify the named node, text, field and parent at row 1, byte column 8 of `src/worker.py` | `identifier`, `refresh`, `name`, `function_definition` | One Python `node_at` with text |
| Find every C++ method definition named exactly `seal` under `flow` | `Gauge::seal` with `static int seal()` at `flow/vault.h:1` and `Vault::seal` with `static void seal()` at row 5 | One scoped `definitions` with `method`, literal name and details |
| Ask which `seal` in the header to trace if several fit | Both qualified names, rows and a clarification question | One local-name `callers` or header `outline` with C++ specified |
| Find callers of `Vault::seal` in `flow` with a one-file budget counting the header | Definition at row 5, only header examined, other callers possible | One scoped `callers` with `maxFiles: 1` |
| List all public module functions in `compute.py` | Full typed signature at row 0 | One `outline` |

Freeze answer and route counts before testing the candidate. Score the
actual commands, arguments, project, evidence and answer independently.
On the baseline, a custom query or syntax tree route for the two new tasks
needs the required setup, exact evidence and no unrelated reads or retries.
A byte offset used as a row fails the answer check. A tool error followed
by an otherwise correct retry fails the route check.

The initial candidate pilot used an extra definition search in both MCP
overview sessions. One searched the project for the filename stem, the
other rechecked a complete outline. We moved the single-file API guidance
ahead of name searches and clarified the stopping rule. The scored run
restarted all tasks with the revised skill. Pilot requests are excluded.

## Client results

Each row combines two trials. Pairs show correct answers and accepted
routes in that order. Tokens include reported input (including cached prefixes) and
output (including reasoning), summed across completed inference turns
with a tool catalog. Missing usage on an interrupted stream contributes
no tokens. One baseline method session reached the step limit. Client
timing includes start-up. Model runs and native checks shared a host.

| Interface and task | 8.6 answers / routes | 9 answers / routes | 8.6 tokens | 9 tokens |
| --- | ---: | ---: | ---: | ---: |
| MCP node | 2 / 0 | 2 / 2 | 49,749 | 31,811 |
| MCP method | 2 / 0 | 2 / 1 | 76,130 | 37,708 |
| MCP ambiguity | 1 / 1 | 2 / 1 | 40,169 | 29,257 |
| MCP partial | 2 / 2 | 2 / 2 | 27,140 | 28,985 |
| MCP overview | 2 / 2 | 2 / 2 | 26,155 | 29,117 |
| CLI node | 0 / 0 | 2 / 2 | 34,833 | 17,837 |
| CLI method | 1 / 0 | 2 / 2 | 120,027 | 15,668 |
| CLI ambiguity | 2 / 0 | 2 / 1 | 23,292 | 20,011 |
| CLI partial | 2 / 2 | 2 / 2 | 14,430 | 16,335 |
| CLI overview | 2 / 2 | 2 / 2 | 14,602 | 16,900 |
| Total | 16 / 9 | 20 / 17 | 426,527 | 243,629 |

Tool calls fell from 57 to 24. Elapsed time fell from 472.9 to 336.6
seconds and reported tokens fell 42.9%. The partial and overview tasks
cost more tokens on both interfaces. The larger skill and catalog add
input even when the tool choice stays the same. Two repetitions on
these fixtures cannot predict performance on other projects.

On MCP one successful method search was followed by three unnecessary
file reads. Another session read the header directly to ask which method
to trace. On CLI one ambiguity request omitted the language on a shared
header and retried. All three answers were correct. Every task on each
interface met or exceeded its frozen counts and had at least one correct
answer on an accepted route.

For the separate full-read controls, each session read all 292 lines
once and returned the correct signature and row. Both paired seeds on
each interface used the intended routes. Median reported input fell from
21,053.5 tokens for a full read to 13,680 for an outline over MCP (35.0%)
and from 14,672.5 to 7,353.5 over CLI (49.9%). The controls are excluded
from the table.

The proxy recorded connections closing without usage on an additional
stream in one baseline CLI method run and in the four full-read controls.
The shell reported errors from the proxy. All 44 scored sessions had
complete answers and tool traces. The totals cover reported usage only.
No candidate task in the table lacked a usage record.

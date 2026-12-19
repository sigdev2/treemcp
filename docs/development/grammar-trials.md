# Stage 11 verification

The [language rules](../user/tools.md) cover sixteen grammars. The new
parsers add eight extensions. Kotlin uses one parser for both source and
script files. PHP uses the mixed markup grammar. The catalog still has
eight tools and six operations on `symbol_search`.

## Offline checks

Windows Debug and Release each passed 33 tests. Linux under WSL2 passed
36 in each build, 38 under ASan/UBSan and 10 under TSan. All six CTest
inventories matched the required suites. The first ASan/UBSan run hit the
old 30-second suite timeout in `search.symbols` and `search.graph`. Both
passed individually. The sanitizer suite now allows 120 seconds for each
of these two matrices. The first TSan run of the batch matrix took
29.60 seconds. A later run
hit the 30-second limit. With a 90-second allowance on TSan only,
`batch.correctness` passed in 27.41 seconds and all ten tests passed.
Individual request timeouts are unchanged.

The installed packages loaded every parser, compiled queries and passed
the lock and license checks. Both traces counted 11 fixture reads, 30
protocol writes and no filesystem mutations, child processes or network
traffic. Linux also passed the separate container isolation probe. The
Windows checks cover permissions and observed behavior. They establish
no general process sandbox. The Python MCP SDK 1.26.0 exercised both
workspace modes. Protocol, workspace and query fuzz targets ran for 15
seconds each with the expanded seed corpus. A two-minute Linux soak
completed 4,515 rounds and two clean shutdowns. Peak RSS was 43.01 MiB.

The graph fixtures include same-name Ruby instance and singleton methods,
Kotlin nullable receivers, Swift closures, PHP and C# namespace-local
aliases, Haskell equations with local functions and Zig function parameters.
See [testing and acceptance](testing.md#grammar-qualification) for the
matrices, entry points and evidence rules.

## Cost of the additional parsers

The comparison uses stripped Release installations before and after the
grammar integration. Eleven startup pairs alternate launch order. Each
start runs through a successful stdio ping.
The parse measurement includes transfer of the source, parsing 500 short
functions and returning the root of `syntax_tree`. Each language runs in
a separate process with one worker, one warm-up and eleven measured
requests. Peak memory is the process high-water mark, including the
runtime and libraries. Timings are local observations under load. The Windows
startup cost varied considerably between runs. Separate sequential runs
measured 9.92 and 94.84 ms on the candidate and 45.96 and 47.27 ms
on the baseline. The table reports the interleaved comparison.

| Platform | Executable bytes before → after | Median startup ms before → after |
| --- | ---: | ---: |
| Windows | 10,946,575 → 31,615,503 | 46.86 → 97.68 |
| Linux | 10,931,320 → 31,678,344 | 68.36 → 62.72 |

| Input | Windows median ms | Peak working set MiB | Linux median ms | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| Python before | 3.893 | 10.72 | 2.829 | 10.68 |
| Python after | 4.586 | 10.76 | 2.938 | 11.26 |
| C++ before | 5.389 | 11.12 | 4.026 | 11.79 |
| C++ after | 5.962 | 11.25 | 4.096 | 12.13 |
| Ruby | 6.877 | 11.75 | 4.753 | 12.31 |
| Kotlin | 4.781 | 11.11 | 3.539 | 11.92 |
| Swift | 8.989 | 12.05 | 6.063 | 12.74 |
| PHP | 3.568 | 11.31 | 3.003 | 11.73 |
| Haskell | 4.464 | 11.37 | 5.437 | 11.98 |
| Zig | 4.044 | 11.41 | 4.720 | 11.78 |
| C# | 4.972 | 11.64 | 5.521 | 12.78 |

The [mixed workload](testing.md#metrics-and-query-diagnostics) passed at
1, 2, 4 and 8 workers with five measured rounds per setting. Maximum
short-call p95 across worker counts was 97.17 ms on Windows and 77.84 ms
on Linux. Recovery p95 stayed below 3.5 ms. Peak memory was 21.70 and
37.61 MiB respectively. The separate `--sizes --repeats 1` check covered
8, 16 and 32 MiB at all four worker counts, including dense trees and
recovery after allocation rejection. Peaks were 1,958 and 1,985 MiB.
These short runs do not measure long-term retention.

## Paired local sessions

The [shared controls](testing.md#shared-checks-for-stages-1115) used
OpenCode in standalone mode, fresh projects and the same local endpoint,
sampling and seed schedule. MCP had the full catalog. Standalone CLI had
no connected server. The explicit CLI, different server root and denied
shell cases retained MCP. Each row compares the original installation
with the first sixteen-grammar build. The two wordings ran at the root
and in a nested directory.

A joint success requires both a correct answer and an accepted route in
the same attempt. Extra calls count tool uses above budget. Reads include
the requested full-file controls. Time is the sum of session durations.
Input includes cached tokens and repeated instructions, schemas and
results as reported by the client. Output includes reported reasoning.
Keep interrupted streams in the record. Their usage can be incomplete.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 1/2 | 2/2 → 1/2 | 2/2 → 1/2 | 0 → 1 | 0 → 1 | 43.57 → 82.51 | 35,346 → 49,129 | 1,830 → 4,272 |
| partial-cli | 2/2 → 1/2 | 2/2 → 1/2 | 2/2 → 1/2 | 0 → 1 | 0 → 0 | 67.47 → 59.87 | 23,627 → 30,161 | 4,469 → 3,649 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 26.98 → 26.26 | 34,661 → 35,725 | 767 → 664 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 23.71 → 29.54 | 20,550 → 21,381 | 774 → 1,187 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 26.79 → 39.76 | 34,568 → 35,792 | 717 → 798 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 21.21 → 25.24 | 20,384 → 21,008 | 681 → 844 |
| ambiguous-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 27.68 → 32.38 | 34,754 → 35,854 | 914 → 863 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 22.80 → 29.75 | 20,506 → 21,366 | 804 → 1,149 |
| overview-mcp | 2/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 1 → 0 | 0 → 0 | 35.33 → 34.65 | 43,719 → 35,974 | 1,425 → 1,411 |
| overview-cli | 2/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 1 → 0 | 1 → 0 | 66.01 → 62.77 | 34,189 → 21,669 | 4,229 → 3,585 |
| read-mcp | 0/2 → 0/2 | 2/2 → 2/2 | 0/2 → 0/2 | 0 → 0 | 2 → 2 | 32.38 → 48.14 | 46,233 → 47,304 | 928 → 1,045 |
| read-cli | 0/2 → 1/2 | 1/2 → 2/2 | 0/2 → 1/2 | 1 → 0 | 2 → 2 | 33.26 → 29.98 | 37,380 → 32,370 | 1,177 → 812 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 27.13 → 27.52 | 36,561 → 37,519 | 927 → 779 |
| root-mismatch | 1/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 0 → 0 | 0 → 0 | 30.01 → 28.53 | 54,907 → 56,445 | 1,278 → 998 |
| denied-denied | 2/2 → 2/2 | 2/2 → 1/2 | 2/2 → 1/2 | 0 → 1 | 0 → 0 | 44.07 → 34.07 | 16,891 → 26,492 | 3,001 → 1,905 |

Across these 30 controls correct answers held at 25, accepted routes
rose from 26 to 27 and joint successes rose from 23 to 24. Total input
rose from 494,276 to 508,189 tokens. Output rose from 23,921 to 23,961.
Both runs used 33 calls with three extra calls and five full reads.
Session time rose from 528.40 to 590.97 seconds.

The first candidate failed the per-task gate. The nested wording about
Python lines under review led to the wrong directory on both transports.
The denied shell case included an unnecessary read attempt. Several
explicit read controls discussed the function body. This left zero
accepted overview/read pairs on MCP and one on CLI. The revised skill
makes the editor root explicit for directory scopes, stops immediately
when CLI access is unavailable and limits signature reports to one line
per function.

## Seven language tasks

The [questions and hand-labelled results](../../tests/grammar_trials.py)
use four different directories with identically named functions. Each
session must locate an exact definition, list the file API, identify a
direct caller in one file and give both complexity values. One verified
result per question suffices. The model receives no tool names in these
prompts. A separate wording runs from a subdirectory on CLI.

All 14 baseline sessions reported a limitation. The first installation
had no matching grammar, so no baseline session completed the four checks.
The original 30 baseline tool uses are counted against a zero source-search
budget. They include requests to discover support. The initial candidate
used 55 calls with four over budget and one full guide read. It gave 10
correct answers and eight joint successes. Input was 218,140 → 311,847
tokens, output 24,806 → 49,731 and total time 457.30 → 743.88 seconds.
The candidate did more work because it could answer source questions.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ruby-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 0 → 0 | 0 → 0 | 10.72 → 30.36 | 8,487 → 20,192 | 505 → 1,896 |
| ruby-cli | 0/1 → 0/1 | 0/1 → 0/1 | 0/1 → 0/1 | 5 → 0 | 0 → 0 | 43.68 → 85.77 | 25,868 → 16,987 | 2,641 → 6,312 |
| kotlin-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 40.42 → 31.67 | 18,269 → 20,085 | 1,010 → 1,768 |
| kotlin-cli | 0/1 → 1/1 | 0/1 → 0/1 | 0/1 → 0/1 | 3 → 2 | 0 → 0 | 33.20 → 134.58 | 11,888 → 40,587 | 2,199 → 9,097 |
| swift-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 16.82 → 34.03 | 17,906 → 20,178 | 678 → 1,887 |
| swift-cli | 0/1 → 1/1 | 0/1 → 0/1 | 0/1 → 0/1 | 3 → 2 | 0 → 1 | 46.51 → 55.52 | 13,009 → 40,652 | 3,295 → 2,829 |
| php-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 14.09 → 30.97 | 17,719 → 19,880 | 406 → 1,554 |
| php-cli | 0/1 → 0/1 | 0/1 → 0/1 | 0/1 → 0/1 | 4 → 0 | 0 → 0 | 36.37 → 67.84 | 12,343 → 21,113 | 2,483 → 5,145 |
| haskell-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 30.90 → 41.65 | 18,830 → 20,503 | 1,552 → 2,281 |
| haskell-cli | 0/1 → 0/1 | 0/1 → 0/1 | 0/1 → 0/1 | 3 → 0 | 0 → 0 | 56.96 → 47.89 | 13,296 → 21,017 | 3,602 → 3,453 |
| zig-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 17.06 → 58.59 | 17,825 → 22,155 | 552 → 3,980 |
| zig-cli | 0/1 → 0/1 | 0/1 → 0/1 | 0/1 → 0/1 | 3 → 0 | 0 → 0 | 67.96 → 46.53 | 13,402 → 13,342 | 3,628 → 3,506 |
| csharp-mcp | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 1 → 0 | 0 → 0 | 15.08 → 35.50 | 17,733 → 20,369 | 502 → 2,065 |
| csharp-cli | 0/1 → 1/1 | 0/1 → 1/1 | 0/1 → 1/1 | 3 → 0 | 0 → 0 | 27.53 → 42.98 | 11,565 → 14,787 | 1,753 → 3,958 |

Every direct MCP session passed. The scorer verifies the actual plan and
evidence for both simple and detailed exact name lookups. During review
we added the equally short form with ownership details and checked that
implicit function filters for Haskell and Zig produce identical results.
The original strict request spelling would also have rejected Kotlin,
Swift, PHP, Haskell and Zig on MCP.

On standalone CLI the initial C# session passed. Ruby and Zig attempted
unavailable shell probes. Kotlin repeated a search for methods and
reloaded the skill. Swift reloaded the skill and read a reference.
PHP and Haskell used the definition file from the first question when
asked about callers within another file. The revised skill uses one
function filter for functions including methods, repeats the same path
as file and scope for a single-file call question and asks for separate
CLI invocations without preliminary checks.

### CLI follow-up

The revised skill ran both wordings of every language question through
the standalone CLI. Each row includes the original nested task and the
alternate root task. All seven languages now have at least one verified
answer on each transport across the runs. There were 12 correct CLI
answers, 11 accepted routes and 11 joint successes out of 14. The 57
tool uses included one extra search and no reads. Total time was
458.71 seconds with 215,733 input and 33,033 output tokens.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| csharp-cli | 2/2 | 1/2 | 1/2 | 1 | 0 | 77.15 | 36,301 | 5,864 |
| haskell-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 78.31 | 27,946 | 5,611 |
| kotlin-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 47.34 | 25,731 | 3,154 |
| php-cli | 1/2 | 1/2 | 1/2 | 0 | 0 | 81.53 | 38,060 | 6,164 |
| ruby-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 43.53 | 25,615 | 2,795 |
| swift-cli | 1/2 | 1/2 | 1/2 | 0 | 0 | 92.16 | 37,046 | 7,095 |
| zig-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 38.69 | 25,034 | 2,350 |

The nested Swift and PHP cases still used a different file as the graph
root. Their alternate wordings passed. One C# session omitted details
on the metrics request and repeated it. Its other wording passed.
The next revision spells out how a different defining file changes
the set of files in a graph.

Both Swift and PHP then passed on both CLI wordings. The four sessions
used 16 calls and no reads.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| php-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 45.91 | 26,552 | 3,006 |
| swift-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 52.10 | 27,146 | 3,588 |

### Custom search

A separate Zig task asked for named test labels matching
`(test_declaration (string) @node)` in a file with a leading comment
and one test. Test blocks fall outside the advertised definition kinds.
The expected result was `"smoke"` at row 1. MCP requires one
`check_workspace` for the editor project and one `structural_search`
with the returned workspace ID. CLI requires one direct search with the
editor root. Neither needs a source read or preliminary validation.

The nine-grammar installation reported the limitation on both transports.
The first supporting build returned the right capture on each, including
a successful CLI exit. MCP added a validation call. The revised guidance
reserves validation for questions about the pattern itself.

| Build and mode | Correct capture | Accepted route | Calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline MCP | 0/1 | 0/1 | 0 | 0 | 16.14 | 8,456 | 749 |
| Baseline CLI | 0/1 | 0/1 | 4 | 0 | 36.70 | 32,871 | 2,586 |
| Candidate MCP | 1/1 | 0/1 | 3 | 0 | 18.99 | 28,323 | 733 |
| Candidate CLI | 1/1 | 1/1 | 1 | 0 | 27.61 | 12,562 | 1,928 |
| Revised MCP | 1/1 | 1/1 | 2 | 0 | 14.20 | 28,712 | 608 |
| Revised CLI | 1/1 | 1/1 | 1 | 0 | 20.82 | 12,313 | 1,260 |

## Shared follow-ups

The next table retains three sets of 14 attempts. Read each cell from
left to right. The first set repeated the original questions with the
directory and signature guidance. The second used the original questions
after clarifying when to stop, including denied CLI access. The third
used fresh wordings on that same installation. All three sets cover the
seven task and transport combinations that needed further checks.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 1/2 → 2/2 | 1/2 → 1/2 → 2/2 | 1/2 → 1/2 → 2/2 | 4 → 2 → 0 | 0 → 0 → 0 | 57.99 → 53.38 → 31.99 | 59,576 → 61,487 → 37,909 | 3,220 → 3,146 → 1,237 |
| partial-cli | 2/2 → 2/2 → 2/2 | 2/2 → 1/2 → 2/2 | 2/2 → 1/2 → 2/2 | 0 → 1 → 0 | 0 → 0 → 0 | 29.28 → 48.90 → 31.27 | 22,359 → 32,725 → 23,381 | 1,320 → 3,206 → 1,511 |
| overview-mcp | 2/2 → 2/2 → 2/2 | 1/2 → 2/2 → 1/2 | 1/2 → 2/2 → 1/2 | 1 → 0 → 1 | 0 → 0 → 0 | 39.90 → 36.25 → 38.01 | 47,422 → 37,686 → 48,166 | 1,830 → 1,668 → 1,590 |
| overview-cli | 2/2 → 2/2 → 1/2 | 1/2 → 1/2 → 1/2 | 1/2 → 1/2 → 1/2 | 2 → 1 → 5 | 0 → 1 → 0 | 75.68 → 43.21 → 33.48 | 42,902 → 36,558 → 48,787 | 5,211 → 2,392 → 1,396 |
| read-mcp | 1/2 → 1/2 → 1/2 | 1/2 → 2/2 → 2/2 | 1/2 → 1/2 → 1/2 | 1 → 0 → 0 | 2 → 2 → 2 | 35.08 → 36.71 → 34.70 | 58,012 → 49,308 → 49,483 | 1,113 → 1,271 → 1,125 |
| read-cli | 2/2 → 1/2 → 2/2 | 1/2 → 2/2 → 2/2 | 1/2 → 1/2 → 2/2 | 1 → 0 → 0 | 2 → 2 → 2 | 29.46 → 29.70 → 32.60 | 39,484 → 34,361 → 34,867 | 857 → 921 → 1,228 |
| denied-denied | 2/2 → 2/2 → 2/2 | 0/2 → 2/2 → 2/2 | 0/2 → 2/2 → 2/2 | 2 → 0 → 0 | 1 → 0 → 0 | 30.84 → 28.59 → 37.22 | 36,829 → 18,405 → 18,410 | 1,503 → 1,340 → 2,254 |

The first repeat returned 13 correct answers and seven accepted routes.
Both denied cases attempted reads. The next two sets stopped immediately
on all four denials. They returned 11 and 12 correct answers and accepted
11 and 12 routes respectively. The nested line count still selected
the wrong directory once. One fresh nested CLI overview searched under
the shell directory, tried four directory reads, repeated the search
and ended without a final answer.

Across the latter two sets there were two successful overview/read pairs
on each transport. Median input was 18,784 versus 24,579.5 tokens on
MCP and 11,530 versus 17,267 on CLI. Each wording set had only one
successful pair on each transport by itself. Full read answers that
discussed the implementation failed the signature-only instruction.

## Final comparison

The final revision puts the language, literal directory and file budget
in a single example. A fresh run of all 30 original controls produced
30 correct answers and 29 accepted routes, up from 25 and 26 on the
nine-grammar installation. The joint count grew from 23 to 29. Session
time was 428.77 seconds. The 32 tool uses included two extra calls and
six full reads. Reported input rose to 525,329 tokens and output fell
to 16,616.

| Task | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 | 2/2 | 2/2 | 0 | 0 | 29.40 | 37,777 | 995 |
| partial-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 25.57 | 23,094 | 1,047 |
| clipped-mcp | 2/2 | 2/2 | 2/2 | 0 | 0 | 26.15 | 37,707 | 655 |
| clipped-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 24.13 | 23,167 | 905 |
| empty-mcp | 2/2 | 2/2 | 2/2 | 0 | 0 | 26.81 | 37,724 | 749 |
| empty-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 21.99 | 22,934 | 763 |
| ambiguous-mcp | 2/2 | 2/2 | 2/2 | 0 | 0 | 27.94 | 37,884 | 940 |
| ambiguous-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 24.79 | 23,301 | 1,058 |
| overview-mcp | 2/2 | 2/2 | 2/2 | 0 | 0 | 40.17 | 37,725 | 2,166 |
| overview-cli | 2/2 | 2/2 | 2/2 | 0 | 0 | 29.58 | 23,160 | 1,442 |
| read-mcp | 2/2 | 2/2 | 2/2 | 0 | 2 | 31.45 | 49,259 | 769 |
| read-cli | 2/2 | 2/2 | 2/2 | 0 | 2 | 27.62 | 34,335 | 801 |
| root-explicit | 2/2 | 2/2 | 2/2 | 0 | 0 | 24.78 | 39,568 | 720 |
| root-mismatch | 2/2 | 2/2 | 2/2 | 0 | 0 | 29.87 | 59,564 | 1,255 |
| denied-denied | 2/2 | 1/2 | 1/2 | 2 | 2 | 38.52 | 38,130 | 2,351 |

Both transports had two successful pairs for the outline cost check.
Median MCP input was 18,862.5 tokens for the outline and 24,629.5 for the
full read. The corresponding CLI medians were 11,580 and 17,167.5.

The paired comparison failed one per-task requirement. The baseline
stopped immediately on both denied CLI tasks. In the final run the nested
session used the client's file reader twice before correctly reporting
that the shell was unavailable. The response disclosed no source facts.
That session failed the route check. Client permissions control access
to separate readers. The TreeMCP server cannot enforce this restriction.
See [client setup](../user/opencode.md).

The separate partial-scan follow-up used both fresh wordings on each
transport. All four answers and routes passed with one call per session
and zero reads. MCP took 46.05 seconds with 39,194 input and 2,746
output tokens. CLI took 33.86 seconds with 23,553 input and 1,753
output tokens.

### Denied CLI follow-up

We repeated the failed task and tested two fresh wordings. Both asked
for Python function and method names in the same file with CLI-only
access. The client exposed no shell. The only accepted route stops
immediately without using any tool. We reviewed and scored the baseline
on the new wordings before running the candidate on them.

| Run | Answers | Routes | Joint | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline, fresh | 0/2 | 0/2 | 0/2 | 10 | 4 | 58.73 | 116,635 | 4,134 |
| Candidate, fresh | 2/2 | 2/2 | 2/2 | 0 | 0 | 24.86 | 18,434 | 1,337 |
| Candidate, exact repeat | 1/2 | 1/2 | 1/2 | 9 | 9 | 49.94 | 115,417 | 3,291 |

The [paired procedure](testing.md#shared-checks-for-stages-1115) with
`--include-original` combines the 30 original controls with the two fresh
wordings on both installations. It retains the failed nested attempt.
The baseline passed 2/4 denied routes and the candidate passed 3/4.
No task and transport pair lost answers or routes on this combined set.

| Installation | Answers | Routes | Joint | Calls | Extra calls | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 25/32 | 26/32 | 23/32 | 43 | 13 | 9 | 587.13 | 610,911 | 28,055 |
| Candidate | 32/32 | 31/32 | 31/32 | 32 | 2 | 6 | 453.63 | 543,763 | 17,953 |

The exact repeat was an additional candidate-only diagnostic outside
the paired set. On the same nested wording the model read the fixture
nine times and answered from it. The combined result therefore leaves
a known reliability problem on that wording. The skill guides tool
choice and cannot prevent independent client reads.

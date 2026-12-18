# Stage 10 verification

On 2026-12-18 the working tree passed Debug and Release on Windows
(31 tests each) and Linux under WSL2 (34 each). Linux ASan/UBSan passed
36 tests, including request allocation cleanup for metrics and explanation.
The MCP Python SDK 1.26.0
validated the eight-tool catalog and example responses in project and
multi-project modes. The [analysis suite](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_analysis.py)
checks both interfaces against hand-counted fixtures for all nine grammars.
An early implementation carried decision depth across sibling subtrees.
A Java fixture with a loop, a try block and a switch caught this. The
corrected walk retires completed decisions on entry to every sibling.

A C++ metrics scan over `src` reported 16 missing nodes in seven files
both at `14514b1` and in the working tree. The grammar inserts missing
nodes for some valid default arguments written as `= {}`, among other
cases. The scan returns `partial` on both trees. Treat parser recovery as
a limitation on syntactic evidence, even when the compiler accepts the code.

## Runtime checks

Run the [mixed workload](testing.md#metrics-and-query-diagnostics) with
one warm-up and five measured rounds per worker count. The first three
measurements are median end-to-end milliseconds for `(identifier) @x`
without and with explanation and for detailed Python metrics across
32 files with one overlapping path. Peak resident memory includes the
other requests in the workload. Local builds and tests overlapped these
runs. Use these timings as observations only.

| System | Workers | Validate | Explain | Metrics | Peak MiB | Short p95 ms | Recovery p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 2.39 | 2.41 | 70.82 | 16.4 | 102.23 | 2.81 |
| Windows | 2 | 1.80 | 2.02 | 69.37 | 19.2 | 3.25 | 2.54 |
| Windows | 4 | 1.83 | 2.01 | 70.63 | 21.6 | 3.61 | 2.98 |
| Windows | 8 | 1.86 | 2.78 | 84.12 | 23.1 | 3.99 | 3.39 |
| WSL2 | 1 | 1.79 | 1.47 | 43.27 | 17.8 | 88.25 | 2.06 |
| WSL2 | 2 | 1.86 | 1.75 | 54.09 | 22.3 | 2.71 | 2.14 |
| WSL2 | 4 | 1.96 | 1.83 | 49.46 | 27.5 | 2.89 | 2.73 |
| WSL2 | 8 | 2.01 | 1.90 | 56.01 | 35.4 | 2.86 | 2.48 |

Results were stable across worker counts. Each overload cycle rejected
four excess requests and recovered after cancellation. Short calls and
recovery stayed below the 200 ms p95 gate. The instrumented Linux run
(two workers, two measured rounds) recorded 32 reads and parses for
metrics, one compile and zero source reads or parses for explanation.
Wire sizes were 162 bytes for plain validation, 604–605 for explanation
and 29,126–29,127 for metrics, including IDs.

On both platforms a Python function followed by a padded comment passed
at the default 8 MiB and configured 32 MiB ceilings. One additional byte
failed. MCP and CLI results agreed. Both read-only process traces recorded
ten fixture reads and 20 protocol writes, with no filesystem mutations,
child processes or network activity. The installed Linux reference profile
passed both operations, dense input rejection, shutdown and the separate
containment probe.

## OpenCode tasks

Use the [paired procedure](testing.md#tool-selection-and-token-cost) with
the Windows Release binary and corresponding skill at `14514b1` and the
candidate. Preload the skill as instructions. Run two matching seeds per
task on direct MCP and on CLI with MCP disabled. Allow native reads on
both. Ask for a brief answer with project-relative paths and zero-based
rows for source findings. Give only the task and citation convention.
Freeze baseline scores before testing the candidate.

Use the [stage 9 project](symbol-trials.md#task-only-client-comparison)
with two extra files. Put `pass` on a single line in `review/other.py`.
Use the following LF-terminated source for `review/check.py`.

```python
# review
def clean(v):
    return v

def choose(xs):
    for x in xs:
        if x:
            return x
    return None
```

| Task | Expected evidence | Accepted candidate route |
| --- | --- | --- |
| Prioritize a review of each function in `review/check.py` by physical span, complexity (one plus if and loop decisions) and nesting | `clean` rows 1–2, score 1, depth 0. Review `choose` first, rows 4–8, score 3, depth 2. | One file `metrics` with details |
| Count Python lines under `review` with a one-file budget and report coverage | Only `check.py`, nine lines, seven code, one comment-only and one blank. Directory incomplete. | Scoped `metrics` with `maxFiles` 1 |
| Explain the pattern count, captures and broad matching risk of Python `(_) @item` without running it | One pattern, capture `item`, potentially every named node | One `query_validate` with explanation |
| Check Python `(unknown_node) @x` and give any error offset | Unknown node type at byte 1 | One ordinary `query_validate` |
| Resolve an ambiguous caller question about `seal` in `flow/vault.h` | Both qualified methods, rows 1 and 5, request for clarification | One C++ `callers` with local target or header `outline` |
| List public module functions in `compute.py` | Full typed signature of `scramble` at row 0 | One `outline` |

Check actual arguments, root, tool results and answer separately. For the
baseline allow one full read for function metrics, a directory listing
and one selected file read for scope, and ordinary validation for query
explanation. Extra reads, retries and denied commands fail routing.
An answer that includes punctuation in the named wildcard fails correctness.
The final sibling-depth fix landed during the trials. Replaying all 24
candidate calls on the corrected build returned identical structured results.

## Client results

Each row combines two sessions. Pairs give correct answers and accepted
routes. Tokens include reported input with cached prefixes and output
with reasoning across turns. All 48 main sessions had complete usage.

| Interface and task | 9 answers / routes | 10 answers / routes | 9 tokens | 10 tokens |
| --- | ---: | ---: | ---: | ---: |
| MCP review | 2 / 2 | 2 / 2 | 28,217 | 30,053 |
| MCP scope | 2 / 0 | 2 / 2 | 62,643 | 30,972 |
| MCP explain | 0 / 2 | 2 / 2 | 28,034 | 29,317 |
| MCP validate | 2 / 2 | 2 / 2 | 27,212 | 28,456 |
| MCP ambiguity | 2 / 0 | 2 / 2 | 31,686 | 30,857 |
| MCP overview | 2 / 2 | 2 / 2 | 28,368 | 30,097 |
| CLI review | 1 / 1 | 2 / 2 | 18,246 | 17,374 |
| CLI scope | 2 / 0 | 2 / 2 | 33,032 | 17,272 |
| CLI explain | 0 / 0 | 2 / 2 | 7,920 | 16,344 |
| CLI validate | 0 / 0 | 2 / 2 | 16,525 | 16,206 |
| CLI ambiguity | 2 / 1 | 2 / 1 | 16,487 | 19,509 |
| CLI overview | 2 / 1 | 2 / 2 | 23,504 | 16,820 |
| Total | 17 / 11 | 24 / 23 | 321,874 | 283,277 |

Calls fell from 32 to 24 and elapsed time including startup from 348.19
to 312.76 seconds. Reported tokens fell 12.0% overall. Most savings came
from scoped counts. Several tasks cost more. For example, the CLI baseline
answered both explanation tasks without calling a tool and got the
wildcard wrong. One candidate CLI ambiguity trial used `definitions` and
asked the right clarification question. It missed the route criterion.
Each task on each interface met or exceeded its frozen counts and had at
least one correct answer on an accepted route.

Four additional controls read all 292 lines of `compute.py` once and gave
the correct signature and row. Both seed pairs followed the intended
routes on each interface. Median reported input for MCP fell from 21,684
for full reads to 14,365 for outlines (33.8%). For CLI it fell from
15,127 to 7,891 (47.8%). Each full-read control had an additional closed
stream without reported usage. These controls are excluded from the
table. The sample is small and specific to these fixtures.

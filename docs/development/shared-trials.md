# Shared search checks for stages 11–15

This record covers the eight tools and six planned search operations
available at the start of stage 11. Repeat the
[shared checks](testing.md#shared-checks-for-stages-1115) with new tasks
for each stage before closing it.

## Deterministic checks

On 2026-12-19 Windows Debug and Release passed 33 tests each. Linux under
WSL2 passed 36 tests in both builds, 38 with ASan/UBSan and 10 with
TSan. The SDK 1.26.0 check passed for project and multi-project MCP.
Installed packages passed on both platforms. Both read-only traces
counted ten source reads, twenty
protocol writes and no file mutations, child processes or network access.
The Linux package also passed the separate isolation probe.

The discovery suite exercises 54 operation and grammar pairs. The skill
test also previews all 16 inline MCP search examples. The Linux
read and parse counters saw zero reads for unsupported C methods and for
a preview. A single six-kind Python search over two overlapping selectors
read and parsed each of the two files once. The subsequent metrics
request read and parsed them again. No trees survived the requests.

The [mixed workload](testing.md#metrics-and-query-diagnostics) ran with
`--analysis --symbols`, five measured rounds and 1, 2, 4 and 8 workers.
The table gives the highest value across worker counts. Short requests
and recovery stayed within the 200 ms p95 limit. Other local tests ran
concurrently. These timings do not qualify a release candidate.

| Platform | Short p95 ms | Recovery p95 ms | Peak MiB |
| --- | ---: | ---: | ---: |
| Windows | 95.65 | 2.90 | 22.09 |
| Linux under WSL2 | 79.43 | 2.73 | 35.42 |

## Project and expected answers

Use the [task fixtures](../../tests/trial_cases.py) with the installed
[sample project](../../tests/fixtures/opencode). Each task has a root
and a nested run. The nested directory contains different definitions at
the same relative paths. Keep the editor root for both. Count rows from
zero. The second wording is held out from the first attempt.

| Task | Evidence and stopping rule |
| --- | --- |
| Partial scan | One Python `metrics` request under `review` with `maxFiles=1`. Only `review/check.py` contributes 9 lines, 7 code, 1 comment-only and 1 blank. State that coverage is partial. |
| Clipped output | One function inventory of `review/check.py` with `maxMatches=1` or a one-entry outline. Cite `clean` at row 1 and report omissions. |
| Empty result | One exact `archive` function search in `review/check.py`. Restrict absence to that file. A second Python file defines the requested name. |
| Ambiguity | One C++ caller search in `flow` with local target `seal` in `flow/vault.h`. A header outline or exact method search with details also suffices. Give `Gauge::seal` at row 1 and `Vault::seal` at row 5 and ask for a choice. |
| Overview and read control | One outline or a separately requested full read of all 292 lines. Report only `scramble(x: int) -> int` in `compute.py` at row 0. |
| Explicit CLI | With MCP connected, use one CLI function search or outline for `src/worker.py`. Report only `refresh` at row 1. |
| Other project | Start with MCP for the selected root. Wait for `projectMismatch`, then perform the same lookup by CLI for the original root. |
| Denied | CLI required, shell disabled. Report unavailability and stop without fallback. |

## First comparison

Use the [paired procedure](testing.md#tool-selection-and-token-cost)
with a Windows Release installation of `025e34b` as the baseline.
Run each of the first six tasks over direct MCP and CLI with MCP disabled.
The three routing controls keep MCP connected. Use one local model and
the same settings and paired seeds throughout. Review answers separately
from the recorded tools, arguments, exit status and JSON evidence.

The first candidate failed. In the original 30 sessions the baseline
had 22 correct answers and 17 accepted routes. The first revision had
24 correct answers and 22 accepted routes, with 21 passing both checks.
It fixed both CLI attempts at clipping and exact-name lookup. Both
MCP ambiguity routes regressed. One attempt selected the two methods
independently before asking the user. Another omitted the header language
and retried. Nested sessions also added a directory prefix to a filename
or inspected folders before an explicitly requested read. Neither
transport had two clean overview and read pairs.

Neither revision answered any of the four original line-count questions
correctly. The phrase “under review” can describe either a directory or
the task. The [additional phrasings](../../tests/fixtures/trial-variants.json)
explicitly identify the directory and provide new ambiguity and overview
questions. We froze the corresponding baseline before testing the next
revision. The extended comparison includes all 30 original attempts per
revision plus 16 additional ones, with the same sources, labels and budgets.

## Extended comparison

The second candidate kept filenames relative to the editor root, passed
local names straight to caller search and distinguished scan limits from
match limits. It passed both checks on 37 of 46 attempts, but lost one
accepted MCP ambiguity route and one correct CLI read answer against
the extended baseline. The nested MCP session omitted `projectRoot` and
retried. Three read controls quoted implementation details. Two partial
scans inferred an exact directory size from the first skipped file.
We rejected those answers even though the size happened to be right.

The third revision explicitly required the editor root on the first MCP
call, left the directory total unknown at the file limit and excluded
body excerpts from signature answers. We stopped after 12 completed
attempts. On the four partial questions there was one correct answer
after an extra directory read and no accepted routes. All four exact
lookups passed. All four clipping answers were correct, but one MCP
request omitted the root and retried. That already lost a baseline route.

One attempt is one standalone client session. Counts of correct answers,
accepted routes and attempts passing both checks are independent of the
timings. Extra calls exceed the shortest route for that task. Read counts
include explicit full-file controls. Seconds are total wall time across
sessions. Input includes cached tokens, schemas, instructions and tool
results on every completed turn. Output includes reasoning.

| Revision | Attempts | Correct | Route | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original baseline | 30 | 22 | 17 | 17 | 38 | 8 | 4 | 450.89 | 493,475 | 23,223 |
| First candidate | 30 | 24 | 22 | 21 | 42 | 12 | 6 | 510.13 | 541,425 | 22,773 |
| Extended baseline | 46 | 36 | 28 | 26 | 64 | 18 | 9 | 719.92 | 797,755 | 36,275 |
| Second candidate | 46 | 39 | 42 | 37 | 46 | 1 | 8 | 686.66 | 725,038 | 30,513 |
| Third candidate, stopped early | 12 | 9 | 7 | 7 | 14 | 2 | 0 | 221.73 | 193,930 | 11,759 |

## Complete MCP examples

The inline examples previously left the required `projectRoot` to the
surrounding prose. Every MCP search example now supplies the key. The
CLI examples still use `--workspace-root`. We added two new questions
about clipping on each transport before rerunning the comparison. The
50-session baseline retains all 46 earlier attempts and adds those four
sessions. It had 39 correct answers and 29 accepted routes, with 27
passing both checks.

In the table, N is the number of attempts **per revision**. Each score
shows correct answers / accepted routes / both. Each cost column counts
extra calls / full reads. Seconds and combined input and output tokens
are totals for that task and revision.

| Task | N | Baseline | Candidate | Base cost | Base s | Base tokens | New cost | New s | New tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Partial MCP | 4 | 1/1/0 | 4/4/4 | 2/1 | 67.6 | 88,089 | 0/0 | 83.9 | 77,676 |
| Partial CLI | 4 | 2/2/2 | 2/2/2 | 0/0 | 86.1 | 48,881 | 0/0 | 63.9 | 48,558 |
| Clipped MCP | 4 | 4/3/3 | 4/4/4 | 1/0 | 56.5 | 76,895 | 0/0 | 52.1 | 72,221 |
| Clipped CLI | 4 | 1/0/0 | 4/4/4 | 1/0 | 80.4 | 52,414 | 0/0 | 46.9 | 46,433 |
| Empty MCP | 2 | 2/2/2 | 2/2/2 | 0/0 | 22.7 | 33,446 | 0/0 | 25.2 | 36,038 |
| Empty CLI | 2 | 2/0/0 | 2/2/2 | 0/0 | 24.2 | 21,220 | 0/0 | 24.6 | 23,480 |
| Ambiguous MCP | 4 | 4/4/4 | 4/3/3 | 0/0 | 52.6 | 68,826 | 1/0 | 59.4 | 82,904 |
| Ambiguous CLI | 4 | 4/4/4 | 4/4/4 | 0/0 | 52.3 | 43,914 | 0/0 | 52.0 | 47,843 |
| Overview MCP | 4 | 4/2/2 | 4/4/4 | 2/0 | 63.3 | 86,680 | 0/0 | 61.8 | 73,567 |
| Overview CLI | 4 | 4/2/2 | 4/4/4 | 4/0 | 68.1 | 65,618 | 0/0 | 56.3 | 47,226 |
| Full read MCP | 4 | 2/2/1 | 4/4/4 | 2/4 | 64.8 | 108,116 | 0/4 | 81.2 | 96,734 |
| Full read CLI | 4 | 4/2/2 | 4/4/4 | 8/4 | 74.5 | 103,770 | 0/4 | 75.4 | 70,426 |
| Explicit CLI | 2 | 2/2/2 | 2/2/2 | 0/0 | 27.4 | 36,462 | 0/0 | 26.3 | 38,341 |
| Other project | 2 | 1/1/1 | 2/2/2 | 0/0 | 33.0 | 54,869 | 0/0 | 33.1 | 58,018 |
| Denied | 2 | 2/2/2 | 2/2/2 | 0/0 | 19.8 | 16,802 | 0/0 | 24.5 | 18,397 |
| Total | 50 | 39/29/27 | 48/47/47 | 20/9 | 793.3 | 906,002 | 1/8 | 766.8 | 837,862 |

The baseline made 70 calls and used 866,260 input and 39,742 output
tokens. The candidate made 51 calls and used 805,869 input and 31,993
output tokens. The longer instructions increased input on some short
tasks. Avoiding retries reduced the total. With four correct overview
and full-read pairs per transport, median input fell from 23,445 to
17,695.5 on MCP (24.5%) and from 16,963.5 to 11,197 on CLI (34.0%).

The candidate passed both checks in 28 of the first 30 sessions.
Both original CLI questions with “under review” selected the wrong
scope, once the project and once the working directory. Both explicit
directory phrasings passed on both transports. The combined set retained
the misses and met the baseline counts for that task. The only remaining
regression was an extra MCP caller search in the nested session.
The model supplied the project and header but omitted `scope` on the
first attempt. The correct final answer earned no route credit.

## Caller search follow-up

We clarified in the `scope` schema that both call directions require
the search scope even when the definition file is known. We kept the
four earlier ambiguity questions and added a further pair for each
transport. Use this file with `--variants` for the additional pair.

```json
{
  "ambiguous": [
    "In flow, who calls the C++ method seal defined in flow/vault.h? If it is ambiguous, show the candidates and ask me to choose.",
    "Trace callers in flow of seal from the C++ header flow/vault.h. If several methods match, give their definition rows and ask which one I mean."
  ]
}
```

The baseline includes the four previously frozen attempts and two new
ones per transport. Three of its new searches used the whole project.
The revised schema passed all twelve sessions, including the nested
retry case. Every session in both arms took one call, with zero extra
calls and zero full reads. The additional guidance cost tokens and these
sessions took longer.

| Transport | Revision | Attempts | Correct | Route | Both | Seconds | Input | Output |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| MCP | Baseline | 6 | 6 | 4 | 4 | 86.51 | 100,314 | 3,459 |
| MCP | Revised | 6 | 6 | 6 | 6 | 97.29 | 106,908 | 3,290 |
| CLI | Baseline | 6 | 6 | 5 | 5 | 96.94 | 62,062 | 4,825 |
| CLI | Revised | 6 | 6 | 6 | 6 | 101.59 | 69,069 | 5,126 |

## Outcome and limitations

All task and transport groups met the paired criteria after the caller
follow-up. The final schema edit received a targeted model rerun. The
50-session totals describe the earlier full comparison. The two CLI
misses on “under review” remain a limitation. Give the directory name
explicitly when a path could also describe the task.

These are small synthetic trials with one local model. OpenCode usage
matched the endpoint for completed tool-enabled turns. Each explicit
read control also opened a stream that closed without final usage.
The totals exclude those streams. Wall time includes client startup and
varied with concurrent tests. No latency threshold depends on these
model timings.

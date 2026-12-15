# OpenCode tool selection and token cost

**Stage 8.4 passed on 2026-12-16.** The revised skill gave 28 correct
answers in 28 trials and followed 27 accepted routes. The stage 8.3
baseline gave 27 correct answers and followed 11 accepted routes. Extra
calls fell from 20 to 1. In the second MCP chain trial the revised skill
requested an unnecessary outline before the graph. It reported both
call sites correctly.

| Overview | Correct pairs | Median input with full read | Median input with outline | Reduction |
| --- | ---: | ---: | ---: | ---: |
| MCP connected | 2 | 20,715.5 | 20,037.5 | 3.3% |
| CLI fallback | 2 | 14,757 | 13,006.5 | 11.9% |

The outline saved input on both seeds in both modes. Elapsed time
improved on one seed per mode. The example contains one annotated
Python function with 290 assignments. The first CLI answer called its
top-level summary partial. The outline itself was complete and the
answer included the entire requested signature and correct location.
Short files can cost more to outline than to read.

## Comparison

OpenCode 2.1.4 ran standalone on Windows with the skill preloaded.
The baseline from `16a2db0` and the [revised skill](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md)
used the same Release executable, project permissions and fixed local
profile. The client allowed 16,384 context tokens, 2,048 output tokens
and ten steps. Temperature was 0.2. Each trial used a new session. The
[scoring rules](testing.md#tool-selection-and-token-cost) applied separately
to each task and transport. Both arms received the same task-only prompts
and zero-based citation convention. The read controls explicitly requested
one full read of the same file with the revised skill loaded.

An earlier revision scored 28 answers and 22 routes. It outlined known
functions and lost the selected byte offset. After separating those cases,
a fresh paired comparison on held-out wording scored 28 answers and 28
routes. Subsequent client testing exposed issues with project selection,
fallback and session handling. During those edits two development runs
stopped early after failed checks and a later run missed the chain,
batch and read-control targets.

The tables below show the final revision on the same seven questions
and frozen baseline as the held-out comparison. These are regression
measurements on known prompts. They do not estimate success on new
projects. Manual review checked the final answers against the fixtures.
The baseline cited row 6 instead of row 5 in the second CLI partial scan.
Both revised answers cited row 5 and limited the absence claim to the header.

## Standalone client checks

The [scenario driver](../../tests/check_opencode.py) also tested discovery
of the installed skill, project selection and error handling. In the first
run of the final revision, 19 scenarios passed. On a second stale ID the
agent tried to read the CLI guide and OpenCode denied the read. The unchanged
repeat passed all 20 scenarios, including stopping after the second failure.
This behavior remains variable. These checks are separate from the paired
tool selection trials.

## Task contracts

| Task | Required evidence after workspace selection or CLI guide |
| --- | --- |
| Single | One Python name search under `src`, including methods. Cite `dispatch` and `refresh` at their definition rows. |
| Batch | One batch of two identifier queries in the same scope. Group `Worker` separately from the functions. |
| Direct | One outgoing graph. Cite the call from `launch` to `store` at `flow/entry.cpp:2`. |
| Chain | One two-hop graph. Follow the first edge with `store` calling `Vault::seal` at `flow/jobs.cpp:2`. |
| Select | Choose the void method at `flow/vault.h:5` by signature. Pass its qualified name and byte 74 to the incoming graph. Separate the confirmed call at row 2 from unresolved `item.seal` at row 6 in `flow/jobs.cpp`. |
| Partial | One incoming graph with the header counting against the one-file limit. Cite the definition and acknowledge possible callers in unexamined files. |
| Overview | One outline. Report `scramble(value: int) -> int` at `compute.py:0`. |

Answers and routes are counts out of two. Other columns list seeds 8401
and 8402 in that order. Calls include setup. Reads count whole source files.
Seconds include client startup. Input and output are token counts across
all turns. Local manifests retain the exact profile and artifact hashes.

## MCP

| Task | Run | Answers | Routes | Calls | Extra | Reads | Seconds | Input | Output |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | baseline | 2 | 0 | 2 / 5 | 0 / 3 | 0 / 0 | 12.9 / 18.5 | 19345 / 42427 | 490 / 852 |
| Single | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 10.7 / 8.2 | 19886 / 19855 | 295 / 259 |
| Batch | baseline | 2 | 1 | 2 / 2 | 0 / 0 | 0 / 0 | 10.7 / 10.2 | 19323 / 19167 | 497 / 489 |
| Batch | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 8.6 / 9.9 | 20211 / 20233 | 345 / 440 |
| Direct | baseline | 2 | 1 | 3 / 2 | 1 / 0 | 0 / 0 | 12.1 / 9.2 | 25791 / 18928 | 514 / 364 |
| Direct | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 9.1 / 10.0 | 19991 / 20005 | 342 / 329 |
| Chain | baseline | 2 | 0 | 4 / 5 | 2 / 3 | 0 / 0 | 17.5 / 21.1 | 26877 / 27190 | 1051 / 1372 |
| Chain | revised | 2 | 1 | 2 / 3 | 0 / 1 | 0 / 0 | 13.6 / 16.4 | 20501 / 27734 | 755 / 785 |
| Select | baseline | 2 | 2 | 3 / 3 | 0 / 0 | 0 / 0 | 17.5 / 15.5 | 26348 / 26442 | 899 / 933 |
| Select | revised | 2 | 2 | 3 / 3 | 0 / 0 | 0 / 0 | 14.1 / 16.3 | 27819 / 27869 | 680 / 852 |
| Partial | baseline | 2 | 1 | 3 / 2 | 1 / 0 | 0 / 0 | 18.8 / 15.0 | 26461 / 19131 | 1071 / 990 |
| Partial | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 11.6 / 14.1 | 20155 / 20511 | 632 / 758 |
| Overview | baseline | 2 | 0 | 3 / 3 | 1 / 1 | 0 / 0 | 12.8 / 11.4 | 25540 / 25479 | 583 / 584 |
| Overview | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 12.1 / 10.5 | 20240 / 19835 | 719 / 354 |
| Overview | read | 2 | 2 | 1 / 1 | 0 / 0 | 1 / 1 | 13.7 / 8.3 | 20722 / 20709 | 205 / 142 |

## CLI

| Task | Run | Answers | Routes | Calls | Extra | Reads | Seconds | Input | Output |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single | baseline | 2 | 1 | 2 / 2 | 0 / 0 | 0 / 0 | 17.2 / 13.7 | 14411 / 14045 | 1012 / 647 |
| Single | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 9.2 / 10.3 | 13060 / 13026 | 267 / 230 |
| Batch | baseline | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 14.5 / 14.1 | 14457 / 14453 | 775 / 804 |
| Batch | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 9.3 / 11.3 | 13213 / 13231 | 303 / 385 |
| Direct | baseline | 2 | 0 | 3 / 3 | 1 / 1 | 0 / 0 | 11.8 / 12.4 | 19746 / 19835 | 461 / 520 |
| Direct | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 8.5 / 8.7 | 13014 / 13100 | 210 / 231 |
| Chain | baseline | 2 | 1 | 3 / 2 | 1 / 0 | 0 / 0 | 20.6 / 18.1 | 20749 / 14806 | 1375 / 1214 |
| Chain | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 13.4 / 12.1 | 13513 / 13356 | 740 / 676 |
| Select | baseline | 2 | 2 | 3 / 3 | 0 / 0 | 0 / 0 | 18.6 / 25.2 | 21468 / 21324 | 1330 / 2113 |
| Select | revised | 2 | 2 | 3 / 3 | 0 / 0 | 0 / 0 | 16.9 / 16.4 | 19452 / 19044 | 1081 / 856 |
| Partial | baseline | 1 | 0 | 3 / 4 | 1 / 2 | 0 / 0 | 18.0 / 26.7 | 20481 / 28511 | 1107 / 1971 |
| Partial | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 12.8 / 13.3 | 13449 / 13400 | 722 / 789 |
| Overview | baseline | 2 | 0 | 3 / 3 | 1 / 1 | 0 / 0 | 15.7 / 17.2 | 19849 / 20577 | 813 / 1029 |
| Overview | revised | 2 | 2 | 2 / 2 | 0 / 0 | 0 / 0 | 9.9 / 9.6 | 13006 / 13007 | 310 / 349 |
| Overview | read | 2 | 2 | 1 / 1 | 0 / 0 | 1 / 1 | 10.6 / 8.6 | 14748 / 14766 | 150 / 191 |

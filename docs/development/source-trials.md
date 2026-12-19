# Stage 13 verification

The [search reference](../user/tools.md#read-a-declaration) describes how
to select an implementation, disambiguate a name and check the returned
range. The same native operation serves direct MCP, CLI flags and CLI JSON.

## Selections and shared work

`search.symbols` exercises every advertised definition kind across all
sixteen grammars. The hand-labelled cases check signatures, overloads,
edits, deletions and names shared by a class and a function. They also
cover decorators, templates, attributes, export and linkage declarations,
chained assignments and multiple Haskell equations. A syntax error or
incomplete analysis withholds the body. A selector can still match a
replacement with the same name and offset.

The group tests mix repeated IDs, invalid selectors, ignored files, missing
files, ambiguous names, stale offsets, parse errors and successful rows.
Envelope errors reject the request before reads. Linux `batch.shared-work`
counts two reads and three parses for two distinct files when a shared
header needs C and C++. The output budget test escapes backslashes in a
large body. Two rows return bounded prefixes and fourteen report skipped
work. A file with 4,097 bindings of a single name still returns a separate
unique function.

An independent local check generated 100 groups of sixteen requests on each
platform. It rewrote three Python files between calls and varied
decorators, Unicode method bodies, local and qualified names, duplicate
selections, LF and CRLF. All 1,600 rows per platform matched the expected
bytes, full and returned coordinates and truncation flag.

## Local checks

| Configuration | CTest |
| --- | ---: |
| Windows Release | 33/33 |
| Windows Debug | 33/33 |
| Linux Release | 36/36 |
| Linux Debug | 36/36 |
| Linux ASan and UBSan | 38/38 |
| Linux TSan | 10/10 |

A new C++ linkage fixture ran once against an older sanitizer binary and
correctly detected the missing prefix. The table covers the rebuilt
version. The read-only traces on both platforms recorded 15 fixture reads
and 35 protocol writes per server, with no filesystem mutations, child
processes or network activity. Linux isolation, both extracted archives,
documentation examples and the MCP SDK checks passed.

## Runtime

The mixed workload measured a single function and sixteen selections of
eight distinct functions from one 160-function Python file. Each request
read and parsed the file once. The table gives median milliseconds over
five samples after a warm-up. Peak memory is the highest process peak
across the whole mix, including scans and graphs. The short request ran
while scans were active.

| Platform | Workers | One | Group of 16 | Short query under load | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 8.21 | 10.69 | 56.84 | 17.3 |
| Windows | 2 | 7.13 | 7.98 | 2.19 | 19.1 |
| Windows | 4 | 9.51 | 11.16 | 2.76 | 23.0 |
| Windows | 8 | 11.52 | 13.70 | 2.42 | 23.9 |
| Linux | 1 | 5.25 | 5.70 | 44.60 | 19.2 |
| Linux | 2 | 5.91 | 6.46 | 1.84 | 22.3 |
| Linux | 4 | 5.24 | 5.57 | 1.89 | 27.4 |
| Linux | 8 | 7.44 | 9.46 | 2.16 | 38.4 |

Digests matched across worker counts. The matrix also checked cancellation,
slow readers, recovery, resident memory and open handles. Timings are local
observations. Other workloads ran on the same machine.

## Paired OpenCode sessions

The [task inventory](../../tests/source_trials.py) fixes two wordings per
task, one from the editor root and one from a subdirectory. Each ran
through direct MCP and standalone CLI on the stage 12 installation and on
the candidate. The [shared
checks](testing.md#shared-checks-for-stages-1115) also cover explicit CLI
with MCP connected, a different server root and a missing shell. Each trial
used a fresh project and session with matched model settings and seeds. The
first model request was checked for the loaded skill and available tools.

Arrows compare the baseline with the final candidate. Answers were reviewed
against the expected code and zero-based rows. Routes were scored
independently from recorded calls, CLI exit status and results. **Both**
counts trials that passed both checks. Extra calls exceed the task's call
budget. Reads count full files. Seconds and token counts are sums including
failed attempts. Input includes cached prefixes, instructions, tool schemas
and results. Output includes reasoning.

### Declaration tasks

The known target is `net`. The independent pair is `net` and `tax`. The
dependent task requires seeing `net` before asking for `rebate` in a later
turn. The full-read and separate-search controls explicitly request those
routes. The earlier server lacks `source`, so a correct answer from file
reads can fail the new route check.

| Task | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| known-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 5 → 2 | 3 → 0 | 2 → 0 | 45.02 → 37.53 | 85,045 → 46,145 | 1,736 → 3,448 |
| known-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 2 | 2 → 0 | 2 → 0 | 36.67 → 23.13 | 49,639 → 26,371 | 1,453 → 888 |
| together-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 4 → 0 | 59.23 → 32.37 | 86,597 → 44,698 | 2,244 → 1,607 |
| together-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 8 → 2 | 6 → 0 | 4 → 0 | 50.45 → 49.02 | 52,567 → 29,615 | 2,949 → 3,849 |
| dependent-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 4 | 0 → 0 | 2 → 0 | 55.69 → 32.26 | 63,729 → 66,458 | 2,673 → 1,172 |
| dependent-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 5 → 4 | 1 → 0 | 2 → 0 | 47.11 → 30.68 | 56,686 → 41,398 | 1,934 → 1,477 |
| whole-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 30.26 → 30.16 | 51,351 → 54,383 | 646 → 793 |
| whole-cli | 2/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 3 → 2 | 1 → 0 | 2 → 2 | 33.98 → 26.88 | 43,177 → 37,333 | 1,682 → 837 |
| separate-mcp | 2/2 → 2/2 | 0/2 → 1/2 | 0/2 → 1/2 | 8 → 7 | 4 → 3 | 4 → 0 | 102.20 → 38.88 | 87,690 → 68,048 | 6,345 → 1,871 |
| separate-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 8 → 4 | 4 → 0 | 4 → 0 | 76.33 → 34.98 | 83,489 → 36,042 | 3,853 → 2,188 |
| Total | 20/20 → 20/20 | 3/20 → 19/20 | 3/20 → 19/20 | 57 → 31 | 29 → 3 | 28 → 4 | 536.94 → 335.89 | 659,970 → 450,491 | 25,515 → 18,130 |

Only paired sessions with both a correct answer and an accepted route
contribute to the following medians for the revised skill. Each pair uses
the same wording and seed, with an explicit request for the comparison
route added to the control.

| Task and comparison | Transport | Correct pairs | Calls per task | Median input | Median output |
| --- | --- | ---: | ---: | ---: | ---: |
| Known vs full read | MCP | 2 | 1 vs 1 | 23,072.5 vs 27,191.5 | 1,724 vs 396.5 |
| Known vs full read | CLI | 2 | 1 vs 1 | 13,185.5 vs 18,666.5 | 444 vs 418.5 |
| Together vs separate | MCP | 1 | 1 vs 2 | 21,793 vs 22,453 | 241 vs 865 |
| Together vs separate | CLI | 2 | 1 vs 2 | 14,807.5 vs 18,021 | 1,924.5 vs 1,094 |
| Outline vs full read | MCP | 2 | 1 vs 1 | 21,832 vs 27,676 | 863.5 vs 714 |
| Outline vs full read | CLI | 2 | 1 vs 1 | 13,162.5 vs 18,988 | 1,006 vs 691 |

The four requests for a known implementation took one search each. All four
independent pairs used one grouped request. The dependent questions
required two successive searches on each transport. The final nested MCP
control for two **separate** searches prefixed the current directory on
both paths, listed the project and retried. This adds three calls and
leaves only one clean MCP pair for the cost comparison. The final answer
was right.

The scorer uses start timestamps for two independent calls in one turn.
OpenCode emitted the second result first in two root sessions. Rescoring
the records from all four installations corrected those two route scores
without changing any other result. Dependent searches still require
distinct turns.

Input across the twenty questions fell 31.7%. Total input plus output fell
31.6%. For the CLI pair, grouping reduced median input but increased median
output. A parallel pair of separate MCP calls can fit in one model turn, so
saving a call need not save a full turn.

### Grouped paths and line numbering

The interim version labelled “Shell check” passed 19/20 answers and 19/20
routes with 18 passing both. It made 30 calls, two extra, with four full
reads in 304.78 seconds. It used 472,419 input tokens and 12,715 output
tokens. The nested MCP question asking for the two functions “respectively”
led to a working-directory prefix on both paths, a directory read and a
corrected search. In the explicit CLI full-read control the client quoted
the right function but added the wrong row for its helper. The reader
labelled the fourth line 4. The requested zero-based row was 3.

For each affected case we repeated the original wording and tried two new
phrasings in the same directory and mode. On the interim version the exact
nested repeat again prefixed the subdirectory. The baseline also confused
the helper row in its full-read repeat. The final skill tells the client to
preserve item paths and convert one-based reader lines to zero-based rows.
TreeMCP coordinates already use zero-based rows. These follow-ups are
separate from the twenty trials above. One new wording requesting both
functions led to two individual calls with the final skill.

| Installation | Task | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | Together, MCP | 3/3 | 0/3 | 0/3 | 14 | 11 | 6 | 77.65 | 126,003 | 3,716 |
| Baseline | Full read, CLI | 2/3 | 3/3 | 2/3 | 3 | 0 | 3 | 37.85 | 52,602 | 924 |
| Shell check | Together, MCP | 3/3 | 2/3 | 2/3 | 6 | 3 | 0 | 80.09 | 83,991 | 5,568 |
| Shell check | Full read, CLI | 1/3 | 3/3 | 1/3 | 3 | 0 | 3 | 40.12 | 55,544 | 1,169 |
| Final skill | Together, MCP | 3/3 | 2/3 | 2/3 | 4 | 1 | 0 | 60.39 | 68,138 | 3,611 |
| Final skill | Full read, CLI | 3/3 | 3/3 | 3/3 | 3 | 0 | 3 | 38.45 | 55,564 | 771 |

For the separate-search control we repeated the nested MCP wording and
tried the same two paraphrases with the explicit request for one search per
function. The table counts the three additional attempts on each
installation.

| Installation | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 3/3 | 0/3 | 0/3 | 12 | 6 | 6 | 128.39 | 154,645 | 6,480 |
| Final skill | 3/3 | 2/3 | 2/3 | 7 | 1 | 0 | 61.27 | 113,929 | 2,971 |

The exact repeat passed. The wording asking for the full code followed by
the second function caused one incorrect prefix and a retry. The client
still sometimes interprets project-relative paths from the working
directory.

### Shared controls

| Task | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 34.54 → 32.25 | 40,845 → 43,410 | 1,666 → 1,190 |
| partial-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.34 → 28.63 | 24,374 → 26,386 | 1,247 → 1,307 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 24.72 → 28.33 | 40,265 → 43,242 | 686 → 712 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 22.84 → 25.37 | 24,430 → 26,340 | 923 → 876 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.39 → 25.91 | 40,061 → 43,127 | 601 → 620 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 25.76 → 23.16 | 24,289 → 26,145 | 924 → 815 |
| ambiguous-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 32.27 → 29.88 | 40,345 → 43,428 | 905 → 1,019 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 28.11 → 27.30 | 24,519 → 26,579 | 1,194 → 1,257 |
| overview-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 36.79 → 36.97 | 40,449 → 43,664 | 1,446 → 1,727 |
| overview-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 30.02 → 35.13 | 24,267 → 26,325 | 1,192 → 2,012 |
| read-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 39.01 → 38.54 | 51,881 → 55,352 | 946 → 1,428 |
| read-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 32.53 → 34.44 | 35,660 → 37,976 | 894 → 1,382 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 33.35 → 31.11 | 42,273 → 45,322 | 938 → 1,149 |
| root-mismatch | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 4 → 4 | 0 → 0 | 0 → 0 | 34.02 → 28.63 | 63,292 → 68,071 | 967 → 1,089 |
| denied-denied | 1/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 3 → 0 | 3 → 0 | 0 → 0 | 42.55 → 20.62 | 52,693 → 21,189 | 1,880 → 464 |
| Total | 29/30 → 30/30 | 29/30 → 30/30 | 29/30 → 30/30 | 33 → 30 | 3 → 0 | 4 → 4 | 469.24 → 446.27 | 569,643 → 576,556 | 16,409 → 17,047 |

The interim version with the shell check passed all 30 shared controls. It
made 30 calls with four requested reads in 478.09 seconds, using 573,000
input and 17,030 output tokens. The final skill passed all 30 as well, with
three fewer calls and 7,551 more tokens than the baseline. Input counts
include the longer skill and tool descriptions on turns that request other
operations. For each server-root mismatch, the client waited for
`projectMismatch` before retrying the original project via CLI.

### CLI-only requests without a shell

The original CLI-only task asks for Python function names including methods
in one file. The client had a connected server and a file reader, but
exposed no shell tool. The baseline failed the nested wording and reported
results from MCP. The first candidate failed the root wording by reading
the file. Its final response acknowledged the missing shell. We counted the
fallback as a failure. It passed both exact repeats, then used forbidden
tools on both fresh wordings. One of those sessions made eight MCP calls
and one read.

The shell check distinguishes a configured shell from an available tool and
gives an example of an immediate response without a call. The fresh root
question asks for all Python functions and methods in the file. The nested
question asks which Python functions are declared there, including class
methods.

| Installation and wording | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline, original | 1/2 | 1/2 | 1/2 | 3 | 3 | 0 | 42.55 | 52,693 | 1,880 |
| Baseline, repeat | 1/2 | 1/2 | 1/2 | 2 | 2 | 1 | 46.79 | 40,420 | 2,312 |
| Baseline, fresh | 1/2 | 1/2 | 1/2 | 1 | 1 | 0 | 33.46 | 30,005 | 1,845 |
| First candidate, original | 1/2 | 1/2 | 1/2 | 1 | 1 | 1 | 28.91 | 31,882 | 1,553 |
| First candidate, repeat | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 28.74 | 21,007 | 1,295 |
| First candidate, fresh | 0/2 | 0/2 | 0/2 | 10 | 10 | 1 | 97.33 | 150,282 | 4,161 |
| Shell check, original | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 21.66 | 21,068 | 478 |
| Shell check, repeat | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 18.18 | 21,067 | 425 |
| Shell check, fresh | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 21.22 | 21,077 | 574 |
| Final skill, original | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 20.62 | 21,189 | 464 |
| Final skill, repeat | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 16.38 | 21,193 | 409 |
| Final skill, fresh | 2/2 | 2/2 | 2/2 | 0 | 0 | 0 | 16.88 | 21,188 | 498 |

The original 30 controls plus the two fresh wordings passed on 30/32
baseline attempts, 29/32 with the first candidate and 32/32 with the shell
check and the final skill. The exact repeats are shown separately. The
first candidate also passed all twenty declaration trials, with 28 calls,
no extra calls, four requested full reads, 317.13 seconds, 439,640 input
tokens and 11,985 output tokens.

A skill guides tool selection. Enforce mandatory restrictions through
[client permissions](../user/opencode.md). The small sample and variation
between repeated prompts limit conclusions about other clients and models.

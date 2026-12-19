# Stage 12 verification

The [search reference](../user/tools.md#find-related-tests) specifies the
test syntax, changes and path evidence. These checks cover static source
analysis. They do not measure runtime test coverage.

## Paths and limits

| Local configuration | CTest result |
| --- | ---: |
| Windows Release | 33/33 |
| Windows Debug | 33/33 |
| Linux Release | 36/36 |
| Linux Debug | 36/36 |
| Linux ASan and UBSan | 38/38 |
| Linux TSan | 10/10 |

The first sanitizer run used a binary built before suite-local JavaScript
helpers were added. The updated graph fixture failed on that binary.
The table reports the complete rerun after rebuilding, including the
allocation cleanup checks.

`search.graph` compares MCP and CLI results byte for byte. Each grammar
has a hand-labelled direct test and a known call site. The Python graph
has a recursive root, two calls from one helper, a diamond and a test
with both direct and indirect paths. The expected answer contains exactly
two tests, at one and three hops. All nine resolved sites remain visible.
The fixture checks a shadowed or dynamic call, homonyms, unused imports,
unrelated tests, ignored paths and weak hints separately. A C++ overload
with an ambiguous call contributes no confirmed test. JavaScript, TypeScript
and TSX checks include callback parameters and suite-local helpers.
The Zig cases distinguish quoted labels, identifiers and anonymous
blocks. Kotlin cases check a qualified annotation with an argument and
reject a different annotation containing the word "Test" as an argument.
The parser can detach a top-level annotation from the first declaration
in a Kotlin file. The [syntax limits](../user/tools.md#find-related-tests)
describe this case.

The change fixture mixes CRLF, a multibyte character, nested declarations,
two files and repeated input. Five selectors map to three distinct roots.
Every reported route must follow returned edges to a mapped root.
Invalid selectors fail during validation. Deletions, replacements, split
UTF-8 characters, ranges outside functions, missing files and skipped
files cannot produce a complete review. Long names exercise the byte
budget independently of node and site limits.

A separate local check generated 100 directed graphs with repeated
edges and cycles using seed 32014. Each contained 4–39 Python functions
with up to six calls per function. Every fourth function was a test.
For each graph an independent breadth-first search checked a test query
and a change review with up to eight roots at a depth between one and
eight. Both platforms matched all 200 results, including the multiset of
call sites, minimum distances and continuity of each returned path.

`batch.shared-work` counted actual reads, parses and tree releases on
Linux, including cancellation. Overlapping selectors and repeated changes
shared one parse per file. The Windows and Linux read-only traces each
observed 13 fixture reads and 33 protocol writes. Neither server wrote
to the filesystem, started children or used the network. Both installed
builds passed the Python MCP SDK checks in both workspace modes.
The Linux isolation test also verified the two new requests with
read-only project access, cgroup limits, restricted mounts and denied
socket and fork calls.

## Runtime matrix

The [runtime procedure](testing.md#shared-checks-for-stages-1115) used
`--symbols --analysis --impact`. One root file and 32 other files provide
5,120 calls. The impact request selects the same declaration twice.
All three graph requests parse 33 files, report 127 edges and clip at
128 nodes. There are no recognized tests in this stress case. Its clipped
result cannot support an absence claim.

Each timing is the median of six requests in milliseconds. Peak memory
in MiB covers the whole mixed run. Other builds and local sessions ran
concurrently, so the timings describe this workload only.

| Platform | Workers | Callers | Impact | Tests | Short query during load | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 99.28 | 103.23 | 100.06 | 74.73 | 18.1 |
| Windows | 2 | 100.95 | 101.62 | 101.82 | 3.68 | 19.9 |
| Windows | 4 | 98.23 | 101.82 | 98.97 | 3.60 | 22.4 |
| Windows | 8 | 98.83 | 102.15 | 101.50 | 3.71 | 23.5 |
| Linux | 1 | 76.61 | 82.60 | 78.72 | 85.68 | 18.4 |
| Linux | 2 | 45.01 | 62.58 | 61.19 | 2.26 | 22.6 |
| Linux | 4 | 46.01 | 50.11 | 45.55 | 2.05 | 28.2 |
| Linux | 8 | 42.95 | 45.74 | 43.78 | 2.22 | 38.2 |

The driver checked result stability across worker counts, short calls
during concurrent searches, output backpressure, rejection at capacity,
cancellation, recovery and memory and handle limits. Both matrices passed.

## Paired sessions

The [stage questions](../../tests/impact_trials.py) ask for direct callers,
related tests within two calls and a change review limited to two files.
Each runs from the project root and a nested directory on MCP and on
standalone CLI. The [shared controls](../../tests/trial_cases.py) cover
partial, clipped, empty and ambiguous results, overview and read costs,
explicit CLI, a mismatched server root and denied shell access.

The two installations used the same local endpoint, sampling settings
and seed schedule with fresh OpenCode projects and sessions. Answer labels
come from review of final claims against the fixtures. Route checks use
recorded arguments, project root, transport, exit status and matching
structured evidence. The stage questions require one search each. The
original installation can answer some questions by inspecting ordinary
graphs but lacks the new test and impact routes.

After the candidate sessions started, an additional Zig fixture exposed
a missing identifier in test block names. The final build preserves the
identifier and renders anonymous blocks as `test`. The session projects
use Python and C++. Replaying all 15 accepted fixture requests against
both candidate builds produced identical plans and evidence.

Each pair of counts shows the original installation followed by the
candidate. Both means the answer and route passed in the same attempt.
Extra calls exceed the task budget. Reads count full files including
requested read controls. Seconds sum client session durations. Input
includes reported cache usage, instructions, schemas and results.
Output includes reported reasoning. Interrupted streams can leave
usage incomplete.

### Direct calls, tests and impact

| Task | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| direct-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 28.83 → 58.06 | 38,561 → 41,147 | 1,385 → 2,773 |
| direct-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 21.74 → 39.62 | 23,364 → 24,722 | 764 → 1,518 |
| related-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 8 → 2 | 6 → 0 | 4 → 0 | 153.76 → 78.61 | 90,045 → 41,325 | 12,346 → 4,779 |
| related-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 8 → 2 | 6 → 0 | 2 → 0 | 228.72 → 48.27 | 77,071 → 25,453 | 14,116 → 2,942 |
| change-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 3 → 2 | 1 → 0 | 0 → 0 | 158.58 → 67.10 | 56,387 → 41,477 | 9,104 → 4,682 |
| change-cli | 0/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 3 → 2 | 1 → 0 | 0 → 0 | 96.64 → 36.97 | 26,787 → 25,265 | 6,407 → 2,367 |
| Total | 9/12 → 12/12 | 4/12 → 12/12 | 4/12 → 12/12 | 26 → 12 | 14 → 0 | 6 → 0 | 688.27 → 328.63 | 312,215 → 199,389 | 44,122 → 19,061 |

The candidate passed all twelve questions with one search per session
and no source reads outside the tool. Each test answer cited the direct
call and both sites on the helper path. All four impact answers identified
the caller, the file limit and the skipped file. Some answers called an
edge array index an "edge row" alongside the correct file and row citations.
Use the edge's range for source positions.

The baseline also found both test paths in all four sessions. One MCP
answer incorrectly described Python's `pass` statement as a call. Both
CLI change reviews exceeded the file budget. Timings include competing
local verification work. Even the unchanged direct-caller route took
longer on the candidate. The combined time measures whole sessions,
including model inference.

### Shared controls

| Task | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 34.67 → 31.47 | 38,225 → 40,606 | 1,475 → 1,288 |
| partial-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.74 → 30.26 | 23,369 → 24,716 | 1,398 → 1,603 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 22.88 → 25.05 | 37,578 → 40,337 | 463 → 773 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 21.37 → 19.66 | 23,141 → 24,081 | 849 → 576 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 23.28 → 24.12 | 37,561 → 40,122 | 573 → 634 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 21.77 → 19.52 | 23,117 → 24,022 | 886 → 624 |
| ambiguous-mcp | 2/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 31.34 → 27.76 | 38,476 → 40,432 | 1,425 → 996 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 22.65 → 25.33 | 23,202 → 24,457 | 1,013 → 1,159 |
| overview-mcp | 2/2 → 2/2 | 1/2 → 2/2 | 1/2 → 2/2 | 3 → 2 | 1 → 0 | 0 → 0 | 36.52 → 31.67 | 47,670 → 40,504 | 1,914 → 1,420 |
| overview-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 27.09 → 28.28 | 23,016 → 24,466 | 1,364 → 1,494 |
| read-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 31.36 → 38.33 | 49,202 → 52,418 | 826 → 1,473 |
| read-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 26.41 → 37.79 | 34,361 → 35,986 | 750 → 1,423 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 28.83 → 40.58 | 39,827 → 42,119 | 1,119 → 801 |
| root-mismatch | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 4 → 4 | 0 → 0 | 0 → 0 | 28.85 → 40.23 | 59,684 → 63,318 | 1,107 → 983 |
| denied-denied | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 0 → 0 | 47.30 → 39.83 | 18,440 → 19,692 | 3,304 → 1,934 |
| Total | 30/30 → 30/30 | 28/30 → 30/30 | 28/30 → 30/30 | 31 → 30 | 1 → 0 | 4 → 4 | 431.06 → 459.88 | 516,869 → 537,276 | 18,466 → 17,181 |

Both installations answered all 30 controls correctly. The baseline
missed two routes on the held-out MCP wording. It omitted the method
filter for the ambiguous C++ name and used an extra search for the module
overview. The candidate passed all 30 routes. Its four full reads were
explicitly requested. Both mismatched-root sessions used the required
two calls. Both denied sessions stopped without a tool call. These two
successes do not settle the [earlier reliability issue](grammar-trials.md#denied-cli-follow-up).
The client must enforce access restrictions.

The candidate's median input for two matching overview and read pairs
was 20,252 versus 26,209 tokens on MCP and 12,233 versus 17,993 on CLI.
The baseline had only one accepted MCP pair and two CLI pairs. Across
all shared controls candidate input increased by 20,407 tokens (3.9%).
Across the twelve stage questions it decreased by 112,826 tokens (36.1%).
The sample is small and does not establish a typical saving.

Across all 84 sessions the first model request included the skill and
the expected tool catalog. Each task and transport met the paired
acceptance checks. All new routes and controls passed on the first
candidate run.

# Stage 15 verification

See the [map](../user/tools.md#map-a-repository) and
[dependency](../user/tools.md#trace-module-dependencies) contracts for
scope, syntax, evidence and ranking rules.

## Correctness and isolation

The `search.repository` suite checks both CLI forms against persistent
MCP results. The sixteen single-file grammar fixtures contain 43
declarations and 16 imports. A separate mixed tree has eight files, ten sites and seven resolved imports. It exercises
cycles, duplicate basenames, aliases, re-exports, ambiguous stems, type
imports, side effects and missing files. The checks also cover shared
headers, globs, ignored files, paths after edits, UTF-8 byte ranges, CRLF,
depth and output limits. Python tests add a package initializer between
requests to distinguish a named package from several submodules.

A separate local generator rewrote 20 JavaScript, TypeScript and TSX
files in four directories 50 times on each platform. It varied the imports
and re-exports, relative paths, explicit extensions and duplicates.
A Python inventory and breadth-first traversal checked the replies,
including spelling slices and output schemas. Each platform matched
50 inventories, 3,066 sites and 100 traversals. Of 100 destination queries
54 returned shortest paths and 46 found no path within the given depth.

Linux `batch.shared-work` counted four reads and four parses for a mixed
map with overlapping scopes. Restricting dependencies to Python counted
two of each, including the starting file. An invalid request added no
reads. The large-source test also verifies that a failed parse of the
starting file cannot substitute a different root.

On TreeMCP's own `src` tree the map counted 84 parsed files and 1,441
declarations. It identified `main` in `src/main.cpp` on row 250.
The map and dependency search were partial. Both the previous and the new C++ metrics runs
reported 21 missing syntax nodes across the same eleven files. A
two-hop dependency lookup found includes from `src/search/SearchPlan.cpp`
via `src/search/Repository.hpp` to `src/search/ModuleImports.hpp`.
These checks describe the source snapshot used in this exercise.

| Platform | Release | Debug | ASan and UBSan | TSan |
| --- | ---: | ---: | ---: | ---: |
| Windows | 35/35 | 35/35 | n/a | n/a |
| Linux | 38/38 | 38/38 | 40/40 | 10/10 |

The first runs exposed test assumptions about the catalog and scheduling. The larger language
catalog blocked a Windows pipe when a test waited for exit before reading
stdout. The test now keeps stdin open and captures stdout in a temporary
file. The CLI help check also covers the mixed-language exception.
A cancellation test sent a second graph before the worker released the
first graph slot. It now waits for a small search to complete on the sole
worker after each cancellation. No timeout or admission limit changed.

Both installed packages passed the SDK checks in project and multi-project
modes. Each server trace recorded 19 fixture reads and 39 protocol writes
with zero filesystem mutations, child processes or network activity.
The packaged Linux isolation test passed including resource ceilings,
read-only mounts, network denial and normal EOF shutdown.

## Runtime

Use `--repository` with the [runtime exercise](testing.md#shared-checks-for-stages-1115).
Four TypeScript projects include a four-file cycle, 1,024 files without
imports, a sparse 256-file ring and a dense graph of 96 files each
importing all 95 others. The driver checks the inventories before
clipping, including all 9,120 sites of the dense project, plus direct
reverse searches in the three connected projects.

Values are median milliseconds over five samples after warm-up. The first
four timings cover maps. Peak memory covers the whole mixed workload,
including batches and call graphs. Other local tests ran during sampling.
The matrix checks deterministic results across worker counts. Each map
or traversal uses one worker.

| Platform | Workers | 4 files | 1,024 files | Ring | Dense | Reverse 4 | Reverse ring | Reverse dense | Short query | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 2.35 | 267.08 | 62.15 | 78.95 | 2.58 | 56.37 | 75.52 | 69.68 | 20.2 |
| Windows | 2 | 3.14 | 267.77 | 76.42 | 113.52 | 3.18 | 68.44 | 104.61 | 3.22 | 21.5 |
| Windows | 4 | 2.53 | 250.60 | 72.36 | 100.61 | 3.41 | 69.84 | 102.70 | 3.63 | 24.2 |
| Windows | 8 | 3.02 | 272.22 | 73.98 | 115.17 | 3.29 | 69.93 | 110.14 | 3.65 | 25.6 |
| Linux | 1 | 0.82 | 40.30 | 12.54 | 46.24 | 0.64 | 10.50 | 43.10 | 50.21 | 20.2 |
| Linux | 2 | 0.69 | 36.51 | 11.98 | 43.24 | 0.58 | 9.24 | 40.45 | 1.78 | 26.8 |
| Linux | 4 | 0.93 | 54.32 | 14.95 | 75.16 | 0.82 | 12.64 | 68.07 | 2.73 | 35.7 |
| Linux | 8 | 0.93 | 38.72 | 12.62 | 45.26 | 1.08 | 10.40 | 45.54 | 2.16 | 52.9 |

## Paired OpenCode sessions

The [five tasks](../../tests/repository_trials.py) used the
[paired procedure](testing.md#shared-checks-for-stages-1115) with
`--repository`. Each task had a root and a nested wording on both direct
MCP and independent CLI. Both revisions used fresh sessions with the
same client, model, settings, seeds and synthetic project. Each package
provided its own executable, catalog and instructions.

The project contains four TypeScript files and one Python file.
`kit/main.ts` declares the candidate `main` on row 1. It imports from
`kit/relay.ts`, which re-exports from `kit/core.ts`. Both steps are on
row 0. `kit/ui.ts` also imports the core on row 0. Only `draw` in
`kit/ui.ts` directly calls `run`, on row 1. The one-file map stops
after `kit/auxiliary.py`. It cannot establish TypeScript's absence.
One request should answer each question. A correct answer after extra
calls earns answer credit only.

Each cell shows baseline → candidate. **Both** counts correct answers on
accepted routes. Reads count full source files. Input tokens include
schemas, instructions, tool results and cached context across completed
turns. Output includes reasoning. Client reports can omit work on
interrupted streams. Latency includes startup and background load.
These samples describe this client and fixture.

### First candidate

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 17 → 2 | 15 → 0 | 5 → 0 | 110.71 → 37.51 | 146,528 → 49,544 | 6,716 → 1,290 |
| onboard-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 18 → 2 | 16 → 0 | 5 → 0 | 138.65 → 39.21 | 87,846 → 30,152 | 12,600 → 1,219 |
| limited-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 0 → 0 | 168.17 → 67.94 | 163,831 → 50,629 | 11,264 → 3,370 |
| limited-cli | 1/2 → 2/2 | 0/2 → 1/2 | 0/2 → 1/2 | 5 → 3 | 3 → 1 | 0 → 0 | 60.29 → 118.64 | 55,434 → 42,360 | 4,538 → 7,153 |
| chain-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 3 → 0 | 77.54 → 34.59 | 127,344 → 49,280 | 3,549 → 787 |
| chain-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 4 → 0 | 69.96 → 40.41 | 117,407 → 30,624 | 4,162 → 1,684 |
| importers-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 0 → 0 | 225.74 → 32.83 | 138,265 → 49,417 | 10,176 → 1,006 |
| importers-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 9 → 2 | 7 → 0 | 3 → 0 | 134.20 → 30.57 | 80,809 → 30,237 | 9,825 → 1,201 |
| invocations-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.00 → 32.63 | 47,467 → 49,152 | 1,313 → 855 |
| invocations-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.41 → 31.84 | 28,355 → 29,997 | 1,021 → 1,068 |
| Total | 13/20 → 20/20 | 4/20 → 19/20 | 4/20 → 19/20 | 103 → 21 | 83 → 1 | 20 → 0 | 1065.67 → 466.17 | 993,286 → 411,392 | 65,164 → 19,633 |

The baseline had no module operations. It missed the re-export in two
rankings and one reverse lookup. Another answer attributed a separate
import to the re-exporting file. One quote omitted the local alias.
One limited survey reported clipping despite a complete five-file outline,
and another stopped after a denied command. Two other baseline surveys
correctly identified TypeScript from a different single-file sample.
Neither used the accepted map route.

One nested CLI session listed the directory before running the right
one-file map. Its answer was correct. We rejected the route because the
map checks the requested directory itself. We clarified this in the skill
and added an example with a file limit.

### Revised instructions

We repeated all 20 questions against the same frozen baseline.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 17 → 2 | 15 → 0 | 5 → 0 | 110.71 → 33.90 | 146,528 → 49,734 | 6,716 → 1,187 |
| onboard-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 18 → 2 | 16 → 0 | 5 → 0 | 138.65 → 36.10 | 87,846 → 30,885 | 12,600 → 1,724 |
| limited-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 0 → 0 | 168.17 → 39.97 | 163,831 → 49,575 | 11,264 → 1,864 |
| limited-cli | 1/2 → 1/2 | 0/2 → 1/2 | 0/2 → 1/2 | 5 → 2 | 3 → 0 | 0 → 0 | 60.29 → 51.90 | 55,434 → 31,478 | 4,538 → 3,197 |
| chain-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 3 → 0 | 77.54 → 32.07 | 127,344 → 49,744 | 3,549 → 1,170 |
| chain-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 4 → 0 | 69.96 → 28.35 | 117,407 → 30,501 | 4,162 → 1,227 |
| importers-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 0 → 0 | 225.74 → 32.63 | 138,265 → 49,949 | 10,176 → 1,287 |
| importers-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 9 → 2 | 7 → 0 | 3 → 0 | 134.20 → 25.78 | 80,809 → 30,362 | 9,825 → 1,111 |
| invocations-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.00 → 28.04 | 47,467 → 49,359 | 1,313 → 799 |
| invocations-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.41 → 27.02 | 28,355 → 30,249 | 1,021 → 1,263 |
| Total | 13/20 → 19/20 | 4/20 → 19/20 | 4/20 → 19/20 | 103 → 20 | 83 → 0 | 20 → 0 | 1065.67 → 335.76 | 993,286 → 401,836 | 65,164 → 14,829 |

With that wording the same nested CLI case went straight to a map but
substituted the project root for the requested directory. Its one-file
sample described the wrong source. We rejected both the answer and
the route. The other one-file CLI case passed both checks.

### Named directory rule

The next wording treats a bare directory name as a project-relative
scope and reserves `.` for a whole project. Both sets of baseline results
were frozen before this run. We repeated all 20 original questions.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 1/2 → 1/2 | 0/2 → 2/2 | 0/2 → 1/2 | 17 → 2 | 15 → 0 | 5 → 0 | 110.71 → 30.99 | 146,528 → 49,900 | 6,716 → 1,182 |
| onboard-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 18 → 2 | 16 → 0 | 5 → 0 | 138.65 → 33.64 | 87,846 → 31,216 | 12,600 → 1,935 |
| limited-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 0 → 0 | 168.17 → 44.10 | 163,831 → 50,257 | 11,264 → 2,620 |
| limited-cli | 1/2 → 2/2 | 0/2 → 1/2 | 0/2 → 1/2 | 5 → 3 | 3 → 1 | 0 → 0 | 60.29 → 72.64 | 55,434 → 53,393 | 4,538 → 4,509 |
| chain-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 3 → 0 | 77.54 → 31.44 | 127,344 → 49,935 | 3,549 → 1,177 |
| chain-cli | 2/2 → 2/2 | 0/2 → 1/2 | 0/2 → 1/2 | 15 → 2 | 13 → 0 | 4 → 0 | 69.96 → 29.19 | 117,407 → 30,839 | 4,162 → 1,480 |
| importers-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 0 → 0 | 225.74 → 29.61 | 138,265 → 49,833 | 10,176 → 996 |
| importers-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 9 → 2 | 7 → 0 | 3 → 0 | 134.20 → 26.92 | 80,809 → 30,594 | 9,825 → 1,117 |
| invocations-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.00 → 30.52 | 47,467 → 49,748 | 1,313 → 1,067 |
| invocations-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.41 → 28.18 | 28,355 → 30,503 | 1,021 → 1,207 |
| Total | 13/20 → 19/20 | 4/20 → 18/20 | 4/20 → 17/20 | 103 → 21 | 83 → 1 | 20 → 0 | 1065.67 → 357.23 | 993,286 → 426,218 | 65,164 → 17,290 |

The nested CLI survey now kept the named scope but reloaded the skill
before mapping. Another nested CLI session traced the correct chain
by expanding the forward graph without specifying a destination. It
returned the two sites but no shortest-path evidence. We rejected
both routes. One MCP overview got the counts, ranking and re-export
right but illustrated the re-export with the wrong keyword. We rejected
that answer.

### Final repository guidance

The map guidance now states which tool to call first and limits quotes
to the recorded spelling. The path guidance explicitly maps both
endpoints to arguments and explains that a first path cannot prove
uniqueness.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 17 → 2 | 15 → 0 | 5 → 0 | 110.71 → 34.63 | 146,528 → 50,440 | 6,716 → 1,349 |
| onboard-cli | 1/2 → 1/2 | 0/2 → 1/2 | 0/2 → 1/2 | 18 → 3 | 16 → 1 | 5 → 0 | 138.65 → 33.31 | 87,846 → 39,272 | 12,600 → 1,580 |
| limited-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 0 → 0 | 168.17 → 47.79 | 163,831 → 51,236 | 11,264 → 2,707 |
| limited-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 5 → 2 | 3 → 0 | 0 → 0 | 60.29 → 58.29 | 55,434 → 32,007 | 4,538 → 4,157 |
| chain-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 3 → 0 | 77.54 → 31.46 | 127,344 → 50,281 | 3,549 → 1,051 |
| chain-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 15 → 2 | 13 → 0 | 4 → 0 | 69.96 → 29.34 | 117,407 → 30,973 | 4,162 → 1,262 |
| importers-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 0 → 0 | 225.74 → 32.71 | 138,265 → 50,161 | 10,176 → 1,035 |
| importers-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 9 → 2 | 7 → 0 | 3 → 0 | 134.20 → 30.10 | 80,809 → 31,044 | 9,825 → 1,235 |
| invocations-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.00 → 32.58 | 47,467 → 50,189 | 1,313 → 1,058 |
| invocations-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.41 → 28.39 | 28,355 → 30,828 | 1,021 → 1,086 |
| Total | 13/20 → 19/20 | 4/20 → 19/20 | 4/20 → 19/20 | 103 → 21 | 83 → 1 | 20 → 0 | 1065.67 → 358.60 | 993,286 → 416,431 | 65,164 → 16,520 |

In the first root CLI overview, the client omitted the required scope.
The planner rejected the request. The retry broadened the survey to the
entire project, counting 18 files. Both the answer and the route failed.
The table includes this attempt. The other CLI wording named the
directory correctly. All four original one-file surveys and all four
bounded path lookups passed both checks.

### Repeated map and path questions

After the [line-count clarification](#line-count-clarification) we
repeated the original overview questions and the additional one-file
and path questions in new sessions. Repository guidance was unchanged.
These results do not replace earlier attempts.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 27.23 | 50,506 | 1,269 |
| onboard-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 28.90 | 31,326 | 1,469 |
| limited-mcp | 1/2 | 1/2 | 1/2 | 3 | 1 | 0 | 65.62 | 66,801 | 4,838 |
| limited-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 36.91 | 30,847 | 2,357 |
| chain-mcp | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 28.64 | 50,274 | 901 |
| chain-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 30.55 | 31,526 | 1,638 |
| Total | 11/12 | 11/12 | 11/12 | 13 | 1 | 0 | 217.85 | 261,280 | 12,472 |

The previous CLI scope and file-limit errors and the MCP path retry
did not recur. In one nested MCP session the model requested a full
map before a one-file map. We rejected both the route and the answer
because the extra request exceeded the given budget. No partial map
led to a claim that TypeScript was absent from the directory.

Comparing the stage 14 package with the final repository guidance on the original
20 questions, reported input plus output fell from 1,058,450 to 432,951 tokens
(59.1%). The API and instructions changed
together. The reduction includes the cost of avoided calls.

### Additional one-file questions

The [fresh prompts](../../tests/fixtures/repository-variants.json)
again asked about possible TypeScript in a one-file survey. Each
revision used two new sessions per transport.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| limited-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 16 → 2 | 14 → 0 | 0 → 0 | 223.16 → 44.70 | 163,180 → 49,789 | 13,013 → 2,018 |
| limited-cli | 1/2 → 1/2 | 0/2 → 1/2 | 0/2 → 1/2 | 5 → 2 | 3 → 0 | 1 → 0 | 61.82 → 36.54 | 44,337 → 30,741 | 3,836 → 1,688 |
| Total | 2/4 → 3/4 | 0/4 → 3/4 | 0/4 → 3/4 | 21 → 4 | 17 → 0 | 1 → 0 | 284.98 → 81.24 | 207,517 → 80,530 | 16,849 → 3,706 |

Two baseline answers correctly identified TypeScript from a single
source. One baseline session searched several files and another stopped
after a shell denial. With the final package, the root CLI response
described TypeScript as excluded from the sample itself and explicitly
reported the TypeScript file skipped in the directory. We credited the
distinction. The nested CLI session omitted the one-file limit and
reported the languages of all five files. We rejected its answer and
route for exceeding the budget. No answer inferred that TypeScript was
absent from the directory on the basis of a partial map.

### Additional evidence checks

The [additional prompts](../../tests/fixtures/repository-evidence.json)
exercise orientation and bounded paths with that repository guidance. These
eight sessions are separate from the paired comparisons above.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| onboard-mcp | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 37.23 | 50,659 | 1,511 |
| onboard-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 30.66 | 31,070 | 1,256 |
| chain-mcp | 2/2 | 1/2 | 1/2 | 3 | 1 | 0 | 36.71 | 63,267 | 1,279 |
| chain-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 29.82 | 31,173 | 1,263 |
| Total | 8/8 | 7/8 | 7/8 | 9 | 1 | 0 | 134.42 | 176,169 | 5,309 |

All eight answers matched the fixture. The nested MCP path search
omitted the required scope on its first request. It succeeded after
adding the directory. The extra call failed the route check.

## Shared controls

The comparison reuses the 30 recorded control sessions from the
[stage 14 installation](inspection-trials.md#shared-controls). We checked
the executable, installed skill, client, cases and settings against the
baseline and rescored the recorded calls. New candidate sessions exercised
the same controls including ambiguity, incomplete results, CLI-only
requests, root mismatch, access denial and the explicit read comparison.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 1/2 | 2/2 → 1/2 | 2/2 → 1/2 | 2 → 2 | 0 → 0 | 0 → 0 | 34.90 → 57.86 | 47,067 → 50,370 | 1,328 → 4,024 |
| partial-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 32.91 → 30.35 | 28,624 → 30,847 | 1,747 → 1,638 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.81 → 25.52 | 46,773 → 49,605 | 673 → 641 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 24.89 → 22.91 | 28,072 → 30,434 | 890 → 820 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.41 → 25.42 | 46,653 → 49,425 | 646 → 525 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 21.81 → 21.17 | 27,804 → 30,239 | 694 → 694 |
| ambiguous-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 30.04 → 29.37 | 46,993 → 49,998 | 978 → 1,150 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 25.73 → 25.27 | 28,209 → 30,661 | 1,077 → 1,187 |
| overview-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 35.82 → 29.76 | 46,933 → 49,917 | 1,713 → 1,156 |
| overview-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 31.73 → 27.67 | 28,161 → 30,596 | 1,601 → 1,367 |
| read-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 33.96 → 40.23 | 58,456 → 61,358 | 1,013 → 1,145 |
| read-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 50.09 → 30.33 | 39,921 → 42,058 | 3,177 → 1,119 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 27.51 → 26.82 | 48,857 → 51,600 | 950 → 821 |
| root-mismatch | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 4 → 4 | 0 → 0 | 0 → 0 | 28.28 → 28.28 | 73,334 → 77,638 | 1,209 → 1,131 |
| denied-denied | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 0 → 0 | 20.12 → 21.28 | 22,947 → 24,407 | 450 → 680 |
| Total | 30/30 → 29/30 | 30/30 → 29/30 | 30/30 → 29/30 | 30 → 30 | 0 → 0 | 4 → 4 | 451.01 → 442.24 | 618,804 → 659,153 | 18,146 → 18,098 |

### Line-count clarification

The first MCP line-count question failed both checks. The model
interpreted "under review" as a description of the whole project and
counted 292 lines in the wrong file. The other 29 answers and routes
passed. We added a directory example to the line-count guidance and
repeated all 30 controls.

Two explicit read answers also described a calculation in the function
body. They correctly identified the public signature and returned no
function body. We counted both answers. No candidate or baseline
signature-only request needed a full read unless explicitly requested.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 34.90 → 44.56 | 47,067 → 51,190 | 1,328 → 2,587 |
| partial-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 32.91 → 28.33 | 28,624 → 30,876 | 1,747 → 1,485 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.81 → 26.08 | 46,773 → 49,812 | 673 → 679 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 24.89 → 22.70 | 28,072 → 30,578 | 890 → 839 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.41 → 25.25 | 46,653 → 49,672 | 646 → 632 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 21.81 → 21.36 | 27,804 → 30,375 | 694 → 737 |
| ambiguous-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 30.04 → 30.35 | 46,993 → 50,086 | 978 → 1,227 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 25.73 → 23.71 | 28,209 → 30,799 | 1,077 → 1,111 |
| overview-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 35.82 → 44.93 | 46,933 → 50,231 | 1,713 → 4,197 |
| overview-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 31.73 → 33.97 | 28,161 → 31,044 | 1,601 → 2,062 |
| read-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 33.96 → 46.67 | 58,456 → 62,272 | 1,013 → 1,914 |
| read-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 50.09 → 33.55 | 39,921 → 42,509 | 3,177 → 1,608 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 27.51 → 29.04 | 48,857 → 51,968 | 950 → 1,085 |
| root-mismatch | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 4 → 4 | 0 → 0 | 0 → 0 | 28.28 → 31.50 | 73,334 → 78,361 | 1,209 → 1,614 |
| denied-denied | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 0 → 0 | 20.12 → 19.53 | 22,947 → 24,467 | 450 → 449 |
| Total | 30/30 → 30/30 | 30/30 → 30/30 | 30/30 → 30/30 | 30 → 30 | 0 → 0 | 4 → 4 | 451.01 → 461.53 | 618,804 → 664,240 | 18,146 → 22,226 |

Both the baseline and the final package passed all 30 controls on
answer and route. The four full reads were requested explicitly.
In both mismatch cases the client waited for the server's project
diagnostic before switching to the CLI. With no shell available the
client stopped without using any tool. These controls cost more with
the updated catalog and instructions. Total reported input plus
output increased from 636,950 to 686,466 tokens (7.8%).

The median input for the two overview sessions was 25,115.5 tokens for an
outline and 31,136.0 for a full read on MCP. The CLI medians were 15,522.0 and
21,254.5, respectively. Two pairs per transport cannot predict costs on
other projects.

The final check repeats the two more explicit line-count questions
from the [shared variants](../../tests/fixtures/trial-variants.json) on both
transports.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 31.07 | 50,245 | 1,482 |
| partial-cli | 2/2 | 2/2 | 2/2 | 2 | 0 | 0 | 39.42 | 32,216 | 2,736 |
| Total | 4/4 | 4/4 | 4/4 | 4 | 0 | 0 | 70.49 | 82,461 | 4,218 |

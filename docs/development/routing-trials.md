# Tool selection and grouped requests

For the later skill size comparison see [Reducing context use](#reducing-context-use).
The original routing study reached **38/40 sessions (95%)**, up from 32/40 (80%).
All 40 used the intended calls, including all 16 grouped requests.
The model made 47 calls against a budget of 47. Two final answers had
problems with a Python alias.

The [bilingual trial suite](../../tests/routing_trials.py) asks 20 questions
through both MCP and CLI. The [procedure](testing.md#mixed-requests-and-batches)
uses a fresh project and OpenCode session each time. The English prompts
run at the project root and the Russian prompts in a subdirectory.
Each transport gets ten prompts in each language. The skill is loaded
as project instructions. A separate client check loads the installed
skill with OpenCode's `skill` tool.

The baseline uses the skill from `ff43fef`. All installations use the
same executable, catalog, model, sampling settings, permissions and
fixtures. The 40 prompts and reference requests were fixed before changing
the skill. The scenario set includes an unrelated third file, a decoy in
the nested directory and a second function whose name must be learned
from the first function's body.

## Scoring

A session earns joint credit only if the answer and the requests both
pass. The target of 95% requires 38 out of 40. Review the final response
against the answer key, including any explicit output restrictions.
A missing answer, a false extra total or a contradiction about whether a
query compiled fails this check. Evaluate the calls separately against
reference replies obtained from the installed executable.

The [scorer](../../tests/score_trials.py) checks arguments, project selection,
results and call counts. A single pattern over multiple files uses
`structural_search`. Multiple patterns on those files use one `batch_search`.
Both require a prior workspace check on MCP. A project close was never
requested, so releasing the workspace counts as an extra call. The
reference budget is 47 calls across 40 sessions, including three workspace
checks, two follow-up lookups and two mixed questions requiring a second
operation.

The first eight tasks account for 16 grouped requests. They cover two
custom patterns with and without an invalid item, combined change impact,
mixed-language outlines, two known bodies, one stale selector, multiple
definition kinds and combined line totals over selected files.

## Results

Each row covers all 40 sessions on one skill revision. The two grouped
columns cover the same 16 sessions within each run. Extra calls count
requests beyond the task budget, including denied probes. A session
can fail without any extra calls if its only request uses the wrong tool
or scope. No session read a full source file.

| Skill | Correct answers | Accepted routes | Both | Grouped routes | Grouped both | Calls | Extra |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 37 | 32 | 32 | 11 | 11 | 74 | 27 |
| First revision | 36 | 27 | 26 | 12 | 11 | 63 | 16 |
| Second revision | 36 | 39 | 35 | 16 | 12 | 49 | 2 |
| Third revision | 37 | 36 | 34 | 16 | 14 | 53 | 6 |
| Fourth revision | 39 | 38 | 38 | 15 | 15 | 48 | 1 |
| Fifth revision | 38 | 40 | 38 | 16 | 15 | 47 | 0 |

### Fifth revision

Joint success rose from 18/20 to 19/20 on MCP and from 14/20 to 19/20
on CLI. Grouped requests improved from 11/16 to 15/16 (93.75%).
The 95% overall check passed. The stricter per-task comparison still
flags two answers that passed on the baseline. Both were in Russian.

- In the CLI impact answer, the model substituted `pay` for the caller
  `submit`. The graph shows `submit` calling `charge` under the alias `pay`.
- In the MCP answer about tests, the model gave the correct paths and
  rows. Its explanation could be read as saying that the call to
  `submit` was spelled `pay`. The alias occurs inside `submit` on the
  next edge. The review conservatively withheld credit.

### Fourth revision

The fourth revision also passed 38/40. All 16 grouped answers were
correct. Two sessions failed the route check, both fixed in the fifth
revision.

- For line totals on MCP, the first `metrics` request supplied two paths
  in `scope` and omitted `language`. A retry with the grammar produced
  the right totals. The retry costs route credit.
- For validation on CLI, the model chose `query_validate` and omitted
  `--workspace-root`. The client's shell permissions rejected the command.
  The model reported the denial and stopped without a query diagnostic.

## What changed

- In the baseline, correct answers often concealed repeated shell calls.
  Two patterns on two files took six CLI calls in one session and nine
  in another. One-pattern requests used the wrong tool on both transports.
  The skill now shows shared paths and one query object per pattern. It
  distinguishes `queries`, `items`, `changes`, `kinds` and `scope`.
- The first revision fixed the two custom CLI batches. It also introduced
  path errors. Two attempts to locate a supplied file with `find` were
  denied. Other sessions prefixed the shell directory or widened the
  search to the project. The overall score fell despite fewer calls.
- The second revision made bare filenames explicit and showed how to
  repeat flags in one CLI command. It passed all 16 grouped routes. One
  directory overview still attempted a listing and a whole-project map.
  Four sessions lost answer credit. One contradicted the reported
  compilation error, one omitted the distances of the changed roots,
  one returned no answer text and one added code lines to physical lines.
- The third revision demonstrated how to report physical and code lines
  together. Both totals questions passed. Two impact answers substituted
  an alias for the calling function. Both orientation questions broadened
  the named directory. Two other CLI sessions repeated a search to add
  text or a required scope.
- The fourth revision explains how to read the graph. The affected
  function's qualified name comes from the node. The spelling describes
  the call site. The skill also specifies when to request text, how to
  select a scope and how to map a named directory.
- The fifth revision starts with interface selection. Merely describing
  the shell and executable leaves MCP as the default. It also calls out
  the CLI root for validation, the grammar for scoped metrics and the
  limits of Python import names.

## Loading the installed skill

The [client check](../../tests/check_opencode.py) exercises 22 separate
sessions, including tasks where both MCP and a shell are available.
It verifies actual skill loading, requests and selected response fields.
Keep this count separate from the 40 manually reviewed answers.

The fourth revision passed 18/22. Three sessions chose CLI immediately
despite an available server. These were the grouped signature and body
question, the inventory at the root and the nested inventory with a
different server project. The last case needed an MCP mismatch before
falling back to CLI. A single-kind MCP scenario used three searches
instead of two. Both Python import answers passed the name and row
checks but made an unsupported comment about aliases. The fixture binds
`Path` as `Location`. The inventory gives the local name without a
separate alias flag.

The fifth revision passed **22/22** with the same client checks. Both
mixed questions used exactly one grouped outline and one grouped source
request after loading the skill. With both interfaces available the
default was direct MCP. An explicit CLI request used two shell commands.
The restricted inventories waited for the first kind before requesting
the second. Both project mismatches went through MCP before switching
to CLI for the original editor root.

## Interpretation

The tasks use small synthetic projects and one local model. Each
question has one attempt on each transport per revision. The prompts
were reused during development. These measurements show behavior on
those tasks and do not estimate a success rate on unseen repositories.
The installed-skill assertions cover selected fields of each answer.
Review other claims separately. Client cancellation of some streams
also limits comparisons of token usage.

## Reducing context use

The selected revision (draft 16) cut the skill body by **23.1%** while
keeping all 40 routes and all 16 grouped requests. The same model's
tokenizer counted 5,876 tokens for the control at `e28cd96` and 4,518
for draft 16, after removing the YAML header and trimming whitespace.
The main file keeps interface selection, grouping rules and common
examples. [Additional requests](../../integrations/opencode-v2/.opencode/skills/structural-search/references/requests.md)
cost 1,112 tokens if loaded separately.

### Full runs

The [paired tests](../../tests/paired_trials.py) used the same executable,
client, local model, sampling settings and fixtures. All 40 sessions
preloaded the skill. Input includes cached tokens across all steps.
These are client counts on reused prompts. They do not predict latency
or the savings on other workloads.

| Draft | Answers / 40 | Routes / 40 | Both / 40 | Grouped routes / 16 | Calls | Input tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | 39 | 40 | 39 | 16 | 47 | 882,800 |
| 1 | 36 | 20 | 17 | 11 | 91 | 877,105 |
| 5 | 37 | 39 | 36 | 16 | 48 | 728,384 |
| 6 | 39 | 39 | 38 | 16 | 47 | 728,948 |
| 7 | 38 | 39 | 37 | 16 | 48 | 740,356 |
| 13 | 39 | 40 | 39 | 16 | 47 | 764,604 |
| 16 | 38 | 40 | 38 | 16 | 47 | 766,855 |

The control and drafts 13 and 16 each made 25 MCP and 22 CLI calls
with no full file reads or extra requests. Draft 16 used 13.1% less
input. Output including reasoning went from 28,783 to 28,362 tokens.

Draft 16 met the 95% joint target. The strict per-task comparison
flagged two CLI answers. On `changes-cli`, the control and draft 13
substituted the alias `pay` for the caller `submit`. Draft 16 gave the
right names and distances but incorrectly linked a test to `ship`
instead of `charge`. On `broken-cli`, it reported a compilation error
before matching and then said the patterns had run.

### Loading through the client

The [installed-skill checks](../../tests/check_opencode.py) count tool
attempts after loading, including denials. The control passed 20/22
with 28 attempts. It repeated an imported-call lookup and made a third
request under the single-kind limit. Draft 13 also passed 20/22 with
28 attempts. It shared the single-kind failure and tried the shell
before asking which project to search.

Draft 16 passed **22/22 with 26 attempts**. It asked for a project
before any search, grouped ordinary inventories and used two sequential
requests when the server advertised a single kind per call. No reference
file heading appeared in the model requests. The improved client results
determined the choice over draft 13 despite one fewer correct answer
in the separate 40-session suite.

### Iteration checks

The shortest draft caused six full file reads and 45 extra calls.
Nine of its failures became a quick check using the English `patterns`
prompt and the Russian `apis`, `bodies`, `position`, `mixed`, `related`,
`onboard`, `complex` and `undocumented` prompts. The control passed
twice with 11 calls each time. Each session counts once in a full run.

| Draft | Body tokens | Routes / 9 | Calls |
| --- | ---: | ---: | ---: |
| 1 | 2,213 | 0 | 37 |
| 2 | 2,259 | 3 | 35 |
| 3 | 3,066 | 7 | 20 |
| 4 | 4,083 | 8 | 13 |
| 5 | 3,940 | 9 | 11 |
| 6 | 4,089 | 9 | 11 |
| 7 | 4,105 | 9 | 11 |
| 8 | 4,434 | 8 | 12 |
| 9 | 4,483 | 8 | 12 |
| 10 | 4,497 | 8 | 13 |
| 11 | 4,508 | 8 | 12 |
| 13 | 4,513 | 9 | 11 |
| 16 | 4,518 | 9 | 11 |

Restoring paired examples and literal project-relative paths helped
recover the expected routes. Draft 7 still passed only 10/22 client
checks with the Python inventory examples in a reference file. Later
drafts restored those examples and clarified how to choose the first
request from the server's description. Drafts 12, 14 and 15 stopped
early on path errors and have no nine-session score.

# Testing and release acceptance

Run CTest through the [build helper](build.md). Check `ctest --preset <preset> -N`
before relying on a green build. Python-driven tests disappear if Python was
missing at configure time. CI compares registered suites with
`scripts/check-ci-inventory.py`. Update the inventory when adding a required
suite. Debug and Release run on Windows/MinGW and Linux. Linux also runs
ASan/UBSan, TSan and fuzz jobs. CI checks formatting with clang-format 15.

## What a release must demonstrate

| Area | Acceptance check | Where to look |
| --- | --- | --- |
| Freshness and persistence | All tools operate in read-only directories. Planned searches verify the root directly. Custom file queries use the ID issued by `check_workspace`. Repeated calls see edits and deletions. The process writes only protocol output and native synchronization events during the trace, starts no child and opens no socket. Request allocations are freed after the reply is released. | `workspace.read-only`, Release process traces, Linux ASan `search.request-cleanup` and `protocol.session-memory` |
| Project selection | Compare project MCP, multi-project MCP and one-shot CLI with a nested working directory and known captures. Check project-relative ignores, disallowed paths, cross-session IDs, release during search, cancellation, EOF, directory replacement and races for the last registry slot. | `workspace.stdio`, `scheduler.stdio`, `scheduler.stdio-gates`, `search.cli` and SDK schema checks |
| Wire protocol | Handshake and schemas match the pin. Correlate 1,000 interleaved IDs. Recover from malformed input, cancel queued and running work, suppress unpublished replies and shut down with work outstanding. | `protocol.decoder`, `protocol.stdio`, `scheduler.stdio`, `scheduler.publication`, `search.cli`, SDK 1.30.0 |
| Filesystem boundary | Reject escaping paths and swapped links/junctions. Validate opened handles, retry one changed read, check ignore rules, hidden/binary files, overlapping paths and traversal bounds. | `workspace.stdio`, `workspace.entry-replacement`, `workspace.changed-read`, `workspace.ignore`, Git fixture comparison, Linux `workspace.traversal-limits` |
| Batch results | Compare 16 queries over 1,000 files and two over 10,000 with independent singles and known captures. Verify one read per unique file and one parse per file/grammar, even with overlapping paths. Invalid request structures fail before reads and invalid items leave valid items usable. | `batch.corpus`, `batch.correctness`, Linux `batch.shared-work` |
| File skeletons | Compare both transports to hand-labelled declarations, parent indices, signatures and UTF-8 ranges across all sixteen grammars. Verify nesting, overloads, body omission, freshness and independent output, extraction and syntax flags. | `search.skeleton`, [token measurements](#file-skeleton-token-cost) |
| Syntax and definitions | Check every registered extension in single and batch scans. For each grammar, verify all advertised definition kinds, use spelling ranges for node lookups and declaration ranges for graph roots. Check exact name filtering, clipping, edits and recovery. | `workspace.stdio`, `search.queries`, `search.symbols`, `search.plan`, [stage 9 results](symbol-trials.md) |
| Source metrics and explanations | Check hand-counted lines, declarations, nested decisions, syntax recovery, aggregate limits, shared compiler diagnostics and bounded warnings across all grammars. | `search.analysis`, `scheduler.stdio-gates`, [stage 10 results](analysis-trials.md) |
| Call graphs | Check direct and multi-hop calls, identical names, recursion, diamonds, dynamic and ambiguous sites, cancellation, freshness and limits. Compare both transports on all sixteen grammars. | `search.graph`, `scheduler.stdio`, Linux `batch.shared-work`, [incoming search measurements](#incoming-call-graph) |
| Budgets and scheduling | Require identical bounded selection at 1/2/4/8 workers. Check partial results, full wire bytes, deadlines, cancellation, cleanup, overload recovery and interactive progress. | `batch.correctness`, `scheduler.workers`, `scheduler.stdio`, Linux `search.parallel-order` |
| Client integration | Discover the skill, call the intended tools, verify locations and handle partial results, rejected paths and fallback. | `search.queries` for the paired MCP and CLI examples, `search.cli` for shell syntax, [OpenCode scenarios](#opencode) for real-client calls |
| Hardening, performance and supply chain | Run sanitizers, seeded fuzzing and the short Linux soak. Compare equal search workloads against a correctness oracle. Verify the archive inventory, provider notices, threat review, signature and package in a clean runtime. | [Benchmarks](search-performance.md), [dependency audit](dependencies.md), [security review](security.md#release-package-review), [publication](publication.md) |

Before tagging, require the [local performance checks](search-performance.md#check-a-release-candidate)
for the same commit on both calibrated platforms. Hosted CI runs the
threshold script tests. The machine-specific measurements stay local.

Each public `ci-<preset>` artifact contains the revision, preset and job
status, plus the toolchain, SDK version and Markdown soak summaries when
available. Keep raw test logs, JUnit output, traces and sanitizer inputs
out of the upload list. Run the same preset locally for detailed diagnostics.
Record dated candidate and published-archive results separately. [Release evidence](release-evidence.md)

## Reproduce individual checks

Run from the checkout with the binary's runtime libraries available.

`docs.examples` checks local Markdown links and heading anchors, then runs
the user guide and CLI reference examples on a temporary project. It parses
the command arguments without executing shell scripts. Run it separately
with `python -B scripts/check_docs.py <binary>`. After staging, run
`python -B scripts/check-package.py <install-prefix>` to check links in the
installed tree. It checks the list and contents of the packaged user files,
compares all eight descriptors to the installed schemas,
checks `languages` against CLI help and exercises each advertised operation
through MCP, `search` and `call symbol_search`. It also compares previews
with executed plans, a custom pattern and an explained query. The package
checks and OpenCode trials read their example project from the checkout.
The Docker check mounts it read-only, separately from the archive.

`scheduler.stdio-gates` blocks the writer and the sole worker independently.
It observes queue admission, deadline publication and a ping after cancellation
before releasing either thread. It then checks all 96 catalog replies in order,
the deadline response and continued service. `scheduler.stdio` exercises the
production executable with a disconnected reader, stalled EOF and saturation.

| Check | Prerequisites and command |
| --- | --- |
| SDK | In a fresh x86-64 CPython 3.12 environment on Windows or Ubuntu 22.04, run `python -m pip install --require-hashes --only-binary=:all: -r packaging/mcp-ci-requirements.txt`, then `python -m pip check` and `python tests/check_sdk.py <binary>`. |
| UNC project selection | On Windows, set `TREEMCP_UNC_TEST_DIR` to a writable directory on a configured UNC share before running `workspace.stdio`. |
| Ignore behavior | Run `python -B tests/check_ignore.py <binary> --git`. The committed fixtures also run offline in CTest. |
| Process trace | Run `python -B tests/check_process_trace.py <binary> <new-output-dir>`. Linux needs strace and setpriv for root. Windows needs `--nttrace <path-to-NtTrace64.exe>` and the matching NtTrace.cfg beside it. [NtTrace 1.1](https://github.com/rogerorr/NtTrace/releases/tag/v1.1) |
| Coverage | Configure a fresh Debug tree with `-DCMAKE_CXX_FLAGS=--coverage -fprofile-update=atomic` as one CMake argument. Build, run all CTest suites, then run `python scripts/test-coverage.py <build-dir> --missed` with matching gcov. Platform and compiler affect the denominator. |

## Metrics and query diagnostics

Run `search.analysis` for the [hand-labelled fixtures](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/tests/check_analysis.py).
Compare normal and explained validation, a scoped scan and a single file
through MCP and CLI. Run the mixed Release matrix with
`python -B scripts/qualify-runtime.py <binary> samples.json --analysis`.
Repeat on a separate build with `TREEMCP_SEARCH_PROFILE=ON` and add
`--profile` to verify one read and parse per selected file and one compile
without reads or parses for the explanation. [Stage 10 evidence](analysis-trials.md)

## Position and definition searches

`search.symbols` runs the fixtures in `tests/check_symbols.py` over
CLI and MCP. It checks the name node, field and ancestor chain by
both byte offset and row/column. `search.plan` checks the 16 KiB normalized
plan boundary, the 16-entry diagnostic limit and evidence from files beyond
the displayed path list. `search.queries` checks the shipped examples, including
the method-to-node sequence. `scheduler.stdio-gates` fills the admission
budget with a node lookup, six definition kinds and competing work.
The read-only trace checks the advertised hints and expects nineteen source
reads. Fourteen exercise `symbol_search`, including all eleven operations,
grouped source, filtered definitions and overlapping changes. The rest
exercise the syntax tree and the single and batch query interfaces.
Run `python -B tests/check_process_trace.py <packaged-binary> <fresh-output>`
with strace on Linux or add `--nttrace <NtTrace64.exe>` with the pinned
Windows tracer and its configuration. Exercise all sixteen grammars over
MCP and CLI, a filtered CLI search and a flag-based outline. The harness
starts with `QT_ENABLE_REGEXP_JIT=1`, checks file and process activity and
rejects unexpected executable mappings or protection changes.
Run `ctest -V -R '^workspace.filters$'` for the interpreter measurements.
See [stage 16](hardening.md) for coverage and limits.

`installer.inputs` tampers with each kit input and runs the user guide's
download examples with good and bad local copies. `installer.local-release`
uses two disposable signing keys and local downloads. The Windows fixture
also restores the signing keys from password-protected PFX data. Both
platforms reject a new manifest signed by the retired key.
It exercises local verification, installation, recovery, upgrades and backups.
It rejects missing or invalid signatures, changed manifests and archives,
and checks the tag against the signed filename. Skill tests cover manually
copied headers, matching and newer versions, ambiguous metadata and local edits.
Linux tests simulate apt-get, dnf, yum, zypper and pacman to cover interactive
approval, refusal, missing terminals and failed OpenSSL installation.

On a [profiling build](search-performance.md#profile-a-test-build),
`benchmark.serialization` verifies that recording suppresses the hints
and `package.reject-profile` checks the CPack refusal.

Run the [runtime driver](https://github.com/sigdev2/treemcp/blob/fe080d034a38c3163b733e9e064bde807c7929b6/scripts/qualify-runtime.py) with
`python -B scripts/qualify-runtime.py <release-binary> samples.json --symbols`.
Use `--profile --workers 1 --repeats 1` on a separate instrumented build
to compare phase counts with the results. The candidate workload adds a
node lookup and a five-kind search with overlapping paths. Dense definition
scans fill output admission before cancellation. The [stage 9 report](symbol-trials.md)
records timings, fixture contracts and live agent checks.

## Incoming call graph

Run `python -B scripts/measure-graph.py <release-binary>` from the checkout.
The Windows measurement needs psutil. Linux reads the process high-water
mark from `/proc`. Repeat with a separate build configured with
`-DTREEMCP_SEARCH_PROFILE=ON` and pass `--profile` to check the instrumented
read and parse phases independently of the response counters.

One persistent single-worker server searches a temporary directory of
1,000 Python files with 8,992 definitions. The root appears in overlapping
selectors. Each request must find exactly 100 incoming calls with no partial
results. Discard the warm-up and time ten calls through receipt and JSON
decoding. Peak memory includes the entire server process and warm-up.
On 2026-12-14 both profiling builds recorded 1,000 reads and 1,000 parses
per request. The local Release measurements below use profiling disabled.

| System | Median round trip | Peak resident memory |
| --- | ---: | ---: |
| Windows | 215.45 ms | 17.40 MiB |
| Linux under WSL2 | 73.85 ms | 18.36 MiB |

These measurements describe this fixture and local filesystems. Use the
[performance procedure](search-performance.md) for release thresholds.

## File skeleton token cost

Run `python -B scripts/measure-skeleton.py <binary> <model.gguf>` with
`llama-tokenize` on PATH or supply `--tokenizer <path>`. Compare LF source
with the compact JSON response, excluding the final LF, RPC envelope,
duplicate structured content, tool definitions and prompt. Record the
tokenizer and model revisions with the results.

Compare both short files and generated functions with 512 assignments.
Location and key names can make the JSON larger than short source files.
Measure end-to-end agent cost separately in the OpenCode scenarios.

## OpenCode

On 2026-12-30 all 22 installed-skill scenarios passed with OpenCode 2.7.0
on Windows, a local model and the TreeMCP 1.1.0 Release build.
Each standalone session loaded `structural-search` once through the
client's `skill` tool. Across the 22 sessions the model made 13 MCP calls
and ran 13 CLI commands. The checks cover tool choice, arguments, results
and selected answer fields.

In a separate run of the [setup example](../user/opencode.md#install-in-a-project),
the model added `maxEntries` to `definitions` and needed a second call.
The revised prompt asks for default limits. One repeat returned both
Python groups in one MCP call. A separate Russian prompt traced
`main` → `reset` → `Cache::clear` in one CLI command and cited both call sites.

`search.queries` runs the [skill examples](../../integrations/opencode-v2/.opencode/skills/structural-search/references/workflows.md)
against the [fixture](../../tests/fixtures/opencode) over multi-project MCP
and compares each result with its CLI equivalent. It checks name-only
captures and their rows, a one-entry module outline, the selected method's
byte offset, a one-file caller scan, unresolved dispatch and the difference
between direct calls and a two-hop path. Client runs test tool selection.

The `search.plan` suite compares planned requests through both transports,
including overload selection, stale targets, clipping, unsupported requests,
file budgets and incomplete batches.

For the optional client check use Python 3, Git, Bash, OpenCode and a local
tool-capable OpenAI-compatible endpoint. The [scenario driver](../../tests/check_opencode.py) checks skill discovery, ambiguous projects,
direct MCP, CLI-only operation, explicit CLI requests with MCP available,
a different server root, invalid arguments and permission failures.
The driver runs from the project root and from a nested directory with
decoy files. It records failed routes, checks the remaining scenarios and
exits unsuccessfully if any route failed. An inventory of both definition
kinds normally requires one search. Two additional scenarios set
`--max-batch-queries 1` and require separate, sequential class and function
searches. The MCP scenario supplies the limit through the tool schema.
The CLI scenario checks the flag in both commands. Six scenarios require
one search each for a Python import inventory including future imports,
outgoing calls with mixed type and value imports in TypeScript, or tests
directly calling a Python function through ordinary and aliased imports.
Run each task through MCP and explicit CLI with MCP connected. Check the
reported rows, exclude unrelated tests and distinguish resolved and
unresolved calls.
Two more sessions start in a subdirectory and request both signatures
and selected bodies for two files. Each session must load the installed
skill, then issue one grouped outline and one grouped source request.
One uses MCP and one explicitly requires CLI with MCP connected.
For a checkout omit `--package-root`. On Windows use the installed binary
with its runtime DLLs so the client's Bash process can start it.

```sh
python tests/check_opencode.py /path/to/bin/treemcp \
  --client /path/to/opencode --base-url http://127.0.0.1:8080/v1 --model local-model \
  --package-root /path/to/extracted-package
```

### Tool selection and token cost

For a paired run, install the baseline skill and the candidate separately
in disposable projects. Hold permissions, profile and sources fixed.
For skill-only comparisons use the same executable and catalog. For an
integration change use the matching binary, configuration and tool catalog
for each revision and count the full catalog cost.
Load the skill as project instructions. Give only the task and the citation
convention in the user message. Keep machine-specific paths, identifiers,
inference settings, artifact hashes and raw traces in private run manifests.
Use synthetic project paths and publish only sanitized results.

For [stage 8.5](roadmap.md#85-plan-searches-and-verify-results-deterministically),
use OpenCode as a test client. Exercise direct stdio MCP and run the CLI
with all TreeMCP servers disabled. Also request CLI explicitly with MCP
available. Test a server bound to project A while the task targets project B.
Give the projects identical relative paths and different symbols. Verify
that only the intended project supplies evidence and that the server
continues to serve A. Repeat from a nested directory. Check that ambiguous
projects prompt a question and permission denials stop the search.

Score answers and routes independently. For 8.4 require the workspace check and
matching ID for MCP, or a guide read followed by the configured executable
with the original editor root and JSON on stdin for CLI. For 8.5 require
one `symbol_search` with the actual `projectRoot` on MCP, or one shell
command with the configured binary, `--workspace-root` and `search` on CLI. Inspect the actual MCP calls
or shell commands, project root, operation, scope and evidence. A CLI call
inside an MCP server cannot qualify independent CLI use. Count retries and
verification calls as extra calls. Inspect final claims against the sources,
including names, zero-based rows, graph direction and coverage. Reject
invented edges and claims of absence beyond the files scanned.

Before running the candidate, freeze the baseline answer and route counts
for each task and transport. Require at least those counts, at least one
accepted route and at least one correct answer on an accepted route per
task and transport. For the overview, compare a single outline against an
explicit full read. Require two or more correct pairs on the intended
routes with matching seeds per transport and lower median input for the
outline. Sum input across all turns, including cached prefixes, schemas,
skill text and results. Include reasoning in output counts.
[Stage 8.4 results](opencode-trials.md) and [direct MCP and CLI results](planned-trials.md)

### Mixed requests and batches

See the [recorded comparison](routing-trials.md) for the baseline,
skill revisions and missed cases.

Add `--routing` to each [paired collection](#shared-checks-for-stages-1115)
for the [bilingual suite](../../tests/routing_trials.py). Its 20 questions
each run twice. The English prompt starts at the editor root and the
Russian prompt starts in a subdirectory. The transports alternate between
tasks, giving ten sessions per language on each transport. The two
wordings share an answer key. This design tests both languages but cannot
separate wording effects from working directory effects.

The suite covers all eleven built-in operations. The first eight questions
require grouping with shared paths and queries, multiple change roots,
outline or source items, several definition kinds or a list of scopes.
Controls distinguish one pattern over multiple files, an inline syntax tree,
validation without execution, a dependent helper lookup and a mixed
reference and caller question. The CLI fixture permits the configured
executable and root with `search` and the five relevant `call` commands.

Check the final claims against the printed answer keys. Preserve the
successful part of an incomplete batch. For example, a missing declaration
does not invalidate a returned body. An unknown node type prevents that
pattern from compiling. Count claims that it executed as errors.
Apply the [same review procedure](#shared-checks-for-stages-1115) to every
attempt. For a 95% target run the scorer with the reviewed labels.

```sh
python -B tests/score_trials.py "$candidate_run" --package "$candidate_package" --answers "$candidate_labels" --min-joint 95
```

This requires at least 38 of 40 sessions to have both a correct answer
and an accepted route. The scorer also prints separate totals for MCP,
CLI and the 16 grouped requests. It checks project selection, exact
queries, unique IDs, ordered results and the CLI exit status. It permits
independent operations in either order. The helper lookup and the use
of a workspace ID must wait for the earlier result. The optional
`--baseline` comparison additionally checks each task and transport
for regressions and requires a joint success in every group.

### Grammar qualification

See [stage 11 verification](grammar-trials.md) for local results.

Run `python -B scripts/measure-grammars.py <baseline> <candidate>` with
stripped installations from the same machine. The driver alternates
launch order between pairs. It measures initialization through the first ping,
then starts a separate process per
grammar. Each timed round sends 500 function declarations to
`syntax_tree` and requests only the root. The default is one warm-up and
eleven measured requests per grammar with a single worker. Report peak
working set or RSS and separate the common languages from new inputs.

For the [language questions](../../tests/grammar_trials.py), add
`--grammars` to both collections below and use fresh directories.
Each session covers four independent questions in different directories.
MCP uses the first wording at the editor root. Standalone CLI uses the
held-out wording from a subdirectory. Score one answer per session and
require all four evidence checks to pass. The scorer accepts any order
for the four requests. An exact name lookup may include ownership details
in the same call. Verify the corresponding detailed result independently.
Haskell and Zig can omit the function filter when the normalized plan and
evidence are identical to the explicit request.
On an older installation that lacks a grammar,
record the limitation separately from completed source answers.
For a follow-up use `--swap-grammars` in place of `--grammars`. This runs
CLI at the editor root and MCP with the second wording in a subdirectory.

### Shared checks for stages 11–15

Apply the [post-MVP checks](#post-mvp-acceptance) and repeat this procedure
for each stage. The [shared trial record](shared-trials.md) covers the
initial API. Each stage adds its own fixtures and results.

1. Run the required CTest inventory on both platforms. `search.symbols`
   compares the schemas, discovery and all operation previews with the
   grammar fixtures. `search.plan` exercises project selection and result
   limits. Linux `batch.shared-work` counts reads, parses and tree releases
   independently of the response. Run the read-only traces, resource
   matrix, SDK checks and both installed packages as above.
2. Before changing the skill, extend the [task list](../../tests/trial_cases.py).
   Specify the project, task-only wording, held-out wording, shortest
   acceptable requests, evidence, stopping rule and answer. Add checks for
   the expected evidence in `search.trials`. That offline suite also tests
   the scorer with simulated client events. It requires no model.
3. Collect the baseline from an installed package. The
   [collector](../../tests/paired_trials.py) uses a new project, client
   home and standalone session per attempt. It loads the packaged skill as
   instructions. Use a native OpenCode executable and a trusted local
   endpoint. Keep sampling, seeds and client settings fixed. If the local
   endpoint selects seeds by URL, `{variant}` expands to 0 or 1 for the
   matching prompt across transports, read controls and revisions. Record
   the settings in a private file and pass it with `--settings`. The driver
   fingerprints the file. Verify the applied settings and visible catalog
   at the endpoint independently.
4. Print the prompts, expected answers and actual responses with the
   [scorer](../../tests/score_trials.py). Review the final claims against
   the fixture without awarding points for tool choice. Save a JSON object
   mapping each printed trial ID to a boolean, for example
   `{"partial-mcp-0":false,"partial-cli-0":true}` with the remaining IDs
   included. Score all attempts to freeze `scores.json` before running
   the candidate. Use fresh private directories. They contain local paths,
   settings identifiers and transcripts.

```sh
python -B tests/paired_trials.py "$base_package" "$base_run" --client "$client" --base-url "$endpoint" --model "$model" --settings "$settings"
python -B tests/score_trials.py "$base_run"
python -B tests/score_trials.py "$base_run" --package "$base_package" --answers "$base_labels"
python -B tests/paired_trials.py "$candidate_package" "$candidate_run" --client "$client" --base-url "$endpoint" --model "$model" --settings "$settings"
python -B tests/score_trials.py "$candidate_run"
python -B tests/score_trials.py "$candidate_run" --package "$candidate_package" --answers "$candidate_labels" --baseline "$base_run/scores.json"
```

The scorer parses recorded arguments, verifies the project, transport,
exit status and result against trusted fixture requests, and rejects extra
calls. It never executes recorded shell commands. Compare answer counts
and route counts separately for every task and transport. Each needs at
least one attempt passing both. For overview costs require two successful
pairs and lower median input than a full read on each transport.

For a [fresh wording check](../../tests/fixtures/trial-variants.json)
run the collection steps again in separate directories, adding
`--variants tests/fixtures/trial-variants.json`. Review those answers
separately. To compare all attempts per task and transport, add
`--include-original "$base_run"` and `--include-original "$candidate_run"`
respectively when scoring the two follow-up runs. Supply the combined
baseline scores for that comparison. Freeze both baseline sets before
testing a revised skill. Keep earlier failures in the report and show
which wording caused them. Publish only sanitized counts, costs, timings
and limitations.

For stage 12, repeat the paired collection with `--impact` on both packages
and new output directories. The [task inventory](../../tests/impact_trials.py)
specifies the answers and the accepted one-call plans. For each prompt
verify caller files, zero-based edge rows, every intermediate function and
the two-file limit where requested. The original installation lacks test
selection and impact details. Score its answers independently and count
only a verified operation as an accepted route. The offline graph fixtures
in `search.graph` exercise all sixteen grammars.
Add `--impact` to the candidate runtime matrix for repeated changes and
test searches under graph pressure.

For stage 13 repeat both collections with `--source` and fresh directories.
The [source questions](../../tests/source_trials.py) cover known targets,
independent targets and a helper discovered in the first body. Compare
those sessions with the explicit full read and separate searches. Check
headers, bodies and zero-based declaration starts in the final answers.
The scorer replays only the hand-authored requests and compares grouped
IDs in order. For two separate searches issued in one turn it checks
start timestamps when available, since the second call may finish first.
A helper selection must occur in a later model turn. Keep
the ordinary shared controls for signature-only questions. Add `--source`
to the runtime matrix for a single selection and 16 selections of eight
distinct functions in one file. `search.symbols` includes the exact slice
checks in `tests/source_cases.py` and the matrix of all advertised definition
kinds.

For stage 14 use `--inspection` with the paired collector and the runtime
matrix. The [five tasks](../../tests/inspection_trials.py) include one
direct-call control. Review all locations and roles, documentation status
and the base plus each decision count. Each answer needs one request
limited to the named file. A fallback can produce a correct answer while
failing the route check. `search.inspection` exercises filters, references,
documentation and metric thresholds through direct MCP and both CLI
forms. To repeat the owner filter with fresh wording add
`--variants tests/fixtures/inspection-variants.json` to the inspection
collector. Keep earlier attempts in the comparison. `search.analysis` also verifies that breakdowns reconstruct all
hand-counted scores. Compare the plain and detailed API, name and
function requests over the same 160-function file.

For stage 15 use `--repository` with the paired collector and the runtime
matrix. The [task list](../../tests/repository_trials.py) covers onboarding,
a partial map, a two-hop import path, reverse dependencies and confirmed
calls. The shared overview control covers a known file API. Require one
request per question, correct project paths, and an explicit warning
when the one-file map cannot exclude another language. `search.repository`
checks the sixteen grammars, import spellings, path indices, rankings,
freshness and limits. The runtime matrix generates four module sets
with known file counts and fan-out. Compare both scan and reverse lookup
costs and check the totals before display limits. For the follow-up
questions pass `--variants tests/fixtures/repository-variants.json` to
the paired collector alongside `--repository`. To exercise additional
orientation and path questions use `--variants tests/fixtures/repository-evidence.json`
instead. See the
[stage 15 verification](repository-trials.md) for measurements and
routing errors.

## Sanitizers and fuzzing

- **ASan/UBSan:** use the `linux-asan` configure, build and test presets. The vendored parsers are instrumented.
- **TSan:** use `linux-tsan` with Qt Core 6.12.1 built under Clang 15 TSan so Qt synchronization is visible. Supply the instrumented build in `CMAKE_PREFIX_PATH` and the ordinary kit in `QT_HOST_PATH`. Use the CI fork-based Qt process launcher and run `setarch "$(uname -m)" -R ctest --preset linux-tsan` for the LLVM shadow mapping.
- **Fuzzing** uses the `linux-fuzz` preset with Clang 15. Run `python3 -B scripts/fuzz-smoke.py build/linux-fuzz build/fuzz-smoke` locally. CI exercises RPC, workspace and query targets for 15 seconds per change or 900 seconds on the weekly schedule. The runner keeps logs, inputs and failures in its temporary directory. Retain local diagnostics privately during investigation. Add reviewed synthetic regression cases under `tests/fuzz/regressions/<rpc|workspace|query>/` for replay.
  The query corpus uses examples from `search.queries` for all sixteen grammars.
  Each new seed contains the language ID, query and UTF-8 source separated
  by NUL bytes. The harness also reads the original one-byte grammar selector.

## Soak

The manual [Five-hour search soak](https://github.com/sigdev2/treemcp/actions/workflows/soak.yml)
builds Linux Release at the exact commit selected on `dev` or `main`. It skips
tags and other branches. Choose **Run workflow** and select a profile.
Each job runs for 18,000 seconds after fixture creation, with four workers
and seed 7303. The default is `mixed`.

| Profile | Workload | Interpretation |
| --- | --- | --- |
| `classic` | The original two competing batches, cancellation, file edit, fresh search and ping in each round. | Compare with the [previous five-hour run](release-evidence.md#five-hour-search-soak). Runner hardware can differ. |
| `mixed` | All eight MCP tools, eleven planned operations, sixteen grammars and four scan sizes. | Measures sustained throughput and recovery. Sessions rotate before the 16,384 request ID limit. |
| `long-session` | The same scenarios in a single process. Bursts are paced by IDs actually used, including setup and retries. | Tests resource retention over five hours. The pacing delay is excluded from latency. Throughput is intentionally limited. |
| `all` | Dispatches all three profiles as independent jobs. | Uses three runners when capacity allows. A failed job does not cancel the others. |

For example, use the GitHub CLI to dispatch the mixed profile on `dev`.

```sh
gh workflow run soak.yml --ref dev -f profile=mixed
```

Reproduce one job locally with a Linux Release binary and a new output path.

```sh
profile=mixed
revision=$(git rev-parse HEAD)
python3 -B scripts/soak-search.py build/linux-release/treemcp \
  --revision "$revision" --profile "$profile" --seconds 18000 --interval 60 --output build/soak.jsonl
python3 -B scripts/soak_report.py build/soak.jsonl --profile "$profile" \
  --seconds 18000 --revision "$revision" > build/soak.md
```

### Mixed workload

A seeded shuffle preserves the following counts in every 20 completed rounds.
Percentages describe rounds. Large scans take a disproportionate share of elapsed time.

| Rounds | Checked results |
| ---: | --- |
| 5 | Classic contention, overload, cancellation and a fresh read after an edit. |
| 3 | Function names, ranges and signatures across all grammars, reference roles and ordered grouped outlines and source text. |
| 3 | Direct callers with impact, callees and related tests. A same-name decoy must stay out of the graph. The impact scan reads 1,003 Python files. |
| 3 | Mixed-language inventories, a 1,000-file map, repeatable tied rankings and both edges of a TypeScript import cycle. |
| 2 | Two batch queries over overlapping paths. Rotate through 10, 100, 1,000 and 10,000 files. Check exact hits, reads, parses and query counts. |
| 1 | Grammar discovery, metrics, node selection, syntax tree and query explanation. |
| 1 | Create, edit, rename and delete a declaration, checking the full expected scope after every change. |
| 1 | Register two projects with the same relative path, verify isolation, release both IDs and reject a stale ID. |
| 1 | Check a partial map and a deadline, run an interactive search during a large graph request, cancel the graph and time recovery until a new graph returns correct edges. |

A cancellation may race a completed response. Track the two outcomes separately
and require observed cancellation as well as successful recovery. The mixed
profiles must exercise every scenario, language and size. Linux Release CI
runs 30 seconds of `mixed` and 15 seconds each of `classic` and `long-session`,
then checks the pacing math and rejection of corrupted evidence. Short runs use
a minimum delay of 25 ms per ID in `long-session`.

### Acceptance and evidence

Keep both files from the `soak-<profile>-<commit>-<attempt>` artifact. The
Markdown job summary reports throughput by hour, server CPU (100% per core),
resource peaks, scenario counts and per-operation P50, P95, P99 and maximum
latency. Percentiles use individual observations rounded to microseconds.
The `recovery` measurement includes retries until the graph slot is available.
Compare only like profiles and check sample counts before interpreting tails.

The JSONL records the binary hash, revision, per-interval latency distributions,
PID, progress, memory, open descriptors, thread count, shutdowns and final result.
A round has 45 seconds. Peak RSS across all processes may grow by at most
64 MiB after the first 60 seconds. Between rounds, sampled descriptor and
thread counts must stay within 8 and 4 respectively of the initialized process.
These checks use Linux procfs. They do not measure transient peaks inside a request.

RSS drift is measured separately per PID after five seconds in rotating sessions
and after the full warm-up in `long-session`. The long-session report fits a
linear trend only after at least an hour of post-warm-up observations. Check
sustained growth even when the peak is within budget. The slope alone cannot
establish a leak.

Acceptance requires continuous progress, validated responses, clean shutdowns
and a final `end` with `passed: true` after the requested duration. The reporter
checks the requested profile, revision and duration against the trace. A missing
or inconsistent trace fails the job. A short CI run does not qualify a five-hour run.

## Runtime limits and isolation

`workspace.source-limits` checks the default, a non-MiB value, 16 MiB and
32 MiB just below, at and above the boundary. It compares MCP and CLI,
exercises selected subprojects, passes an outline offset beyond 8 MiB to
both graph interfaces, checks discovery, rejects malformed startup values and
tool overrides, checks unchanged input limits and verifies recovery from
dense parses and cancellation. `workspace.changed-read` covers the retry,
`search.graph` exercises both count and byte exhaustion, and
`scheduler.stdio-gates` checks the exact cost boundary, cancellation and
readmission. Run [the workload matrix](search-performance.md#stage-86-workloads)
on both platforms. Keep the ordinary release gates in place.

On a disposable Linux host with a trusted extracted package, a C compiler
and the [container prerequisites](security.md#linux-reference-container),
run `sudo python3 -B tests/check_isolated.py /path/to/package` from a
trusted checkout. The Linux package smoke job runs the same check.
Require a real outline, two concurrent dense parse diagnostics and ping,
the configured live cgroup values, no OOM kill, clean EOF and cgroup
removal. A second fresh bundle runs a probe under the same policy.
It checks UID/GID, PID, capability bounding set, no new privileges,
descriptors, procfs, visibility of an outside file and actual write,
socket and fork denials. On Windows `workspace.read-only` applies
temporary deny ACLs, tests write attempts and exercises all MCP tools.
[Evidence and scope](release-evidence.md#stage-86-runtime-limits)

## Post-MVP acceptance

Apply these gates to each stage before release. Planned capabilities are not
part of the published tool contract until their implementation and acceptance
checks pass. Update the test inventory, user reference, tool discovery and
structural-search skill as each capability ships. Preserve the existing release gates.

| Area | Required checks |
| --- | --- |
| All new tools | Strict schemas, MCP/CLI parity, explicit grammar coverage, zero-based UTF-8 ranges, fresh results after edit/delete, read-only execution, unsupported combinations, bounded output, deadlines, cancellation and request cleanup. |
| Outlines and call graphs | Hand-labelled outlines and graphs; overloads, nesting, qualification, imports, cycles, ambiguity, unresolved calls, stale roots, bounded expansion and no leakage of omitted bodies. |
| Repository maps and dependencies | Mixed grammars and shared headers, partial inventories, stable rankings, import spellings, reverse and bounded paths, ambiguous modules and separate call evidence. |
| `node_at` | Hand-labelled positions in nested nodes, punctuation, whitespace, empty inputs, UTF-8 multibyte boundaries, EOF, malformed source and invalid coordinates; bounded parent/child context. |
| `symbol_search` | Per-grammar and symbol-kind fixtures, exact names and qualification rules, negative matches, template coverage, safe literal binding, traversal filters and consistent clipping/partial flags. |
| `symbol_search` metrics | Hand-calculated values for empty and mixed-line-ending files, multiline comments, nested declarations, branches, syntax errors and unsupported metrics; deterministic aggregation without double-counting overlapping paths. |
| `query_validate` explanation | Shared validation outcomes, pattern/capture/predicate metadata, unsupported predicates and invalid queries, deterministic warnings, bounded output, and no source reads or query execution in static explanation mode. |
| Resource policy | Mixed workload and overload recovery at supported worker counts, admission release, bounded intermediate results, memory/handle cleanup, short-call progress and slow-reader behavior. Follow the [calibration procedure](search-performance.md#calibrate-admission-and-memory-budgets). |
| Large source opt-in | Default and configured boundary tests, invalid startup values, identical MCP/CLI policy, unchanged other input limits, retries, concurrent large parses, cancellation and high-density trees. Keep the existing ceiling unless the larger range passes resource qualification. |
| Isolation | Test the packaged Linux reference profile with read-only source, network denial, restricted filesystem access and configured resource ceilings. Verify procfs-dependent reads and normal stdio shutdown. Check the actual guarantees before declaring a Windows isolation profile supported. |
| Agent integration | Exercise each search and analysis tool via direct MCP and independent CLI with task-only prompts. Check discovery on both interfaces. Exercise `check_workspace` and `release_workspace` through MCP only. Verify routing, arguments, evidence, handling of ambiguity and partial results, correctness relative to baseline, latency and model-visible token cost. |

Retain reproducible fixture expectations and candidate evidence. A passing
syntax parse does not establish semantic call resolution, and a passing normal
run does not establish sandbox enforcement. Keep these claims separate in the
release record. See [architecture](architecture.md#decisions-for-post-mvp-tools)
and [security](security.md#runtime-isolation-policy).

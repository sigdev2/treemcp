# Client evaluation

## OpenCode

Use a tool-capable model on a trusted OpenAI-compatible endpoint, Git,
Bash, Python and a native OpenCode executable. Run against the installed
package so the client sees the distributed skill and references. Omit
`--package-root` for a checkout.

```sh
python -B tests/check_opencode.py "$binary" --client "$client" \
  --base-url "$endpoint" --model "$model" --package-root "$package"
```

[The driver](../../tests/check_opencode.py) exercises skill discovery,
nested working directories with decoy files, direct MCP, standalone and
explicit CLI, mismatched roots, denial, invalid input and reduced batch
limits. Verify tool selection, actual arguments, exit status, evidence
and the final answer independently. A denied request must stop.

## Paired comparisons

1. Before changing the skill, extend the [task list](../../tests/trial_cases.py).
   Specify the project, task-only wording, held-out wording, shortest
   acceptable requests, evidence, stopping rule and answer. Add checks for
   the expected evidence in `search.trials`. That offline suite also tests
   the scorer with simulated client events. It requires no model.
2. Collect the baseline from an installed package. The
   [collector](../../tests/paired_trials.py) uses a new project, client
   home and standalone session per attempt. It loads the packaged skill as
   instructions. Use a native OpenCode executable and a trusted local
   endpoint. Keep sampling, seeds and client settings fixed. If the local
   endpoint selects seeds by URL, `{variant}` expands to 0 or 1 for the
   matching prompt across transports, read controls and revisions. Record
   the settings in a private file and pass it with `--settings`. The driver
   fingerprints the file. Verify the applied settings and visible catalog
   at the endpoint independently.
3. Print the prompts, expected answers and actual responses with the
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

The scorer compares results against trusted fixture calls without executing
recorded shell commands. Review per-task answer and route counts for both
transports. Require a joint success for each new task and transport, and no
regression on shared controls. An unnecessary read or retry can fail routing
even if the answer is correct. Retain failures when retesting new wording.

| Collection flag | Check |
| --- | --- |
| Default [controls](../../tests/trial_cases.py) | Compare an outline with a full read. Require two successful pairs and lower median input on each transport for an overview cost claim. |
| [`--routing`](../../tests/routing_trials.py) | Group independent requests. Preserve dependencies and partial results. English at the project root and Russian in a subdirectory confound language and location. Use `--min-joint 95` when scoring this suite. |
| [`--grammars`](../../tests/grammar_trials.py), `--swap-grammars` | Repeat language tasks with wording and location swapped across interfaces. |
| [`--impact`](../../tests/impact_trials.py) | Check every caller file, edge row, intermediate function and scope limit. |
| [`--source`](../../tests/source_trials.py) | Compare grouped selectors with separate searches and whole-file reads. A helper discovered in a body needs another turn. |
| [`--inspection`](../../tests/inspection_trials.py) | Verify roles, documentation, base score and decision counts against hand-labelled fixtures. |
| [`--repository`](../../tests/repository_trials.py) | Check map counts, warnings on incomplete scans, paths, reverse imports and direct-call controls. |

Use the same collection flag for both packages. Add `--variants` with a
matching [fixture](../../tests/fixtures/trial-variants.json) in fresh
directories. To combine the attempts, score each follow-up with
`--include-original` pointing to its first run. Freeze baseline labels
before testing the candidate.

## Token cost

Sum model-visible input over all turns including cached prefixes, schemas,
instructions and results. Count reasoning in output. Compare equal tasks,
evidence quality and stopping rules. Record latency and redundant calls
separately. Keep settings, paths and transcripts private.

Run `python -B scripts/measure-skeleton.py <binary> <model.gguf>` with
`llama-tokenize` on PATH or supply `--tokenizer <path>`. Compare LF source
with the compact JSON response, excluding the final LF, RPC envelope,
duplicate structured content, tool definitions and prompt. Record the
tokenizer and model revisions with the results.

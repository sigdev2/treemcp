# Stage 14 verification

See the [search reference](../user/tools.md#find-definitions-by-name)
for filters, [references](../user/tools.md#find-identifier-occurrences),
[decision counts](../user/tools.md#measure-source-code) and
[documentation](../user/tools.md#inspect-documentation).

## Correctness and isolation

The [inspection cases](../../tests/inspection_trials.py) distinguish
a method search, every occurrence of a spelling, confirmed calls,
complexity and missing documentation. The offline `search.inspection`
suite checks MCP and CLI parity across all sixteen grammars. It includes
late matches after 300 unrelated functions, overloads, homonymous owners,
aliases, shadowing, non-code text, grouped files, edits and deletion.
The tests also check documentation markers, decorators, blank lines,
literal strings, unsupported kinds, incomplete syntax and byte clipping.

`search.analysis` recomputes each hand-labelled complexity score from
its base and decision counts. The threshold tests keep nested functions
separate, preserve ties and retain totals under clipping.
`batch.shared-work` verifies two reads and two parses for overlapping
reference scopes on two files and no reads for invalid input.

An independent local check rewrote one Python file 100 times on each
platform. It used Python's AST and tokenizer to check names, documentation,
decisions and positions for 287 classes, 1,490 functions and 1,198 identifier
occurrences, including Unicode, LF and CRLF. All matched. A separate Windows
comparison of 96 ordinary MCP replies across the sixteen languages found no
change in either structured results or their serialized text.

| Configuration | CTest |
| --- | ---: |
| Windows Release | 34/34 |
| Windows Debug | 34/34 |
| Linux Release | 37/37 |
| Linux Debug | 37/37 |
| Linux ASan and UBSan | 39/39 |
| Linux TSan | 10/10 |

An early Windows Debug run hit the 30-second timeout with the new
checks inside `search.symbols`. The new checks now run separately as
a required suite with the same ordinary timeout. Both read-only traces
recorded 17 fixture reads and 37 protocol writes with no filesystem
mutations, child processes or network activity. Linux isolation and
MCP SDK checks on both platforms passed. A package check caught a missing
trial fixture before the installation list was corrected.

## Runtime

The [runtime exercise](testing.md#shared-checks-for-stages-1115)
measured 160 functions with two decisions each. Half had Python docstrings.
Each pair compares the same request with and without optional detail.
The filtered search returns six undocumented matches for a name prefix.
The reference search returns one import and 160 calls in a separate file.
Each request read and parsed its file once.

Values are median milliseconds over five samples after warm-up. The short
query ran alongside scans. Peak memory covers the entire mixed workload,
including graphs and batches. Other local checks ran during collection.
Small timing differences can reflect scheduling and measurement noise.

| Platform | Workers | Outline | With docs | Names | With docs | Scores | Explained | Filtered | References | Short query | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 7.89 | 10.00 | 8.30 | 10.26 | 7.96 | 9.56 | 4.29 | 5.84 | 85.73 | 17.9 |
| Windows | 2 | 7.63 | 12.60 | 8.19 | 9.10 | 8.68 | 9.84 | 4.17 | 5.90 | 3.08 | 21.8 |
| Windows | 4 | 12.13 | 17.61 | 12.53 | 15.26 | 11.03 | 14.45 | 6.58 | 9.24 | 3.62 | 20.7 |
| Windows | 8 | 12.95 | 17.62 | 11.15 | 12.20 | 12.25 | 13.27 | 5.00 | 8.42 | 2.96 | 24.7 |
| Linux | 1 | 4.44 | 6.46 | 4.87 | 6.03 | 5.21 | 6.38 | 2.66 | 2.81 | 66.06 | 18.8 |
| Linux | 2 | 7.41 | 11.02 | 9.92 | 8.84 | 9.11 | 10.76 | 4.90 | 6.00 | 2.58 | 22.6 |
| Linux | 4 | 5.02 | 7.07 | 5.40 | 5.89 | 5.29 | 6.51 | 3.04 | 3.14 | 2.17 | 28.1 |
| Linux | 8 | 9.01 | 10.88 | 10.45 | 10.04 | 9.91 | 9.63 | 5.07 | 5.10 | 2.98 | 40.5 |

## Paired OpenCode questions

The [paired procedure](testing.md#tool-selection-and-token-cost) used
fresh projects and sessions. The first prompt ran at the project root
and the second ran from a nested directory. The local model, sampling
settings, client permissions and project files were the same across
installations. The baseline used the preceding package. Each package
provided its own tool descriptions and skill. The task list and accepted
one-call requests were fixed before the skill change.

Reviewers can reproduce the questions with `--inspection` and the
[collector](../../tests/paired_trials.py). The expected method was
`Cold.get_key`. The code occurrences of `charge` were a definition,
a call in `bill` and a value use. Only `bill` called it directly.
`choose` scored three with one loop and one condition. The two
undocumented functions were `bill` and `choose`.

Each cell shows baseline → final installation. **Both** counts correct
answers with an accepted route. Extra calls exceed the request budget.
Reads count full source files. Input tokens include tools, instructions,
results and cached context across completed model turns. Output includes
reasoning. The client sometimes cancelled a stream on reads. Token counts
use the client's recorded step completions and exclude any unreported
cancelled work. Latency includes client startup and local load.

### Five questions on both transports

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| filtered-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 2 | 2 → 0 | 0 → 0 | 45.44 → 32.89 | 69,676 → 47,328 | 2,510 → 1,174 |
| filtered-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 2 | 2 → 0 | 0 → 0 | 41.44 → 31.99 | 42,842 → 28,885 | 2,217 → 1,654 |
| occurrences-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 12 → 2 | 10 → 0 | 1 → 0 | 105.29 → 31.01 | 132,176 → 47,253 | 5,316 → 1,175 |
| occurrences-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 11 → 2 | 9 → 0 | 2 → 0 | 186.86 → 26.33 | 119,623 → 28,257 | 10,334 → 1,057 |
| incoming-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 52.22 → 26.72 | 44,476 → 46,908 | 1,850 → 686 |
| incoming-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 47.38 → 24.65 | 27,064 → 28,301 | 1,567 → 885 |
| complex-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 2 | 2 → 0 | 0 → 0 | 50.80 → 34.33 | 66,699 → 47,324 | 1,268 → 1,340 |
| complex-cli | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 6 → 2 | 4 → 0 | 0 → 0 | 82.99 → 34.54 | 56,711 → 29,039 | 2,464 → 1,876 |
| undocumented-mcp | 1/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 10 → 2 | 8 → 0 | 0 → 0 | 177.91 → 27.96 | 147,747 → 47,054 | 9,132 → 826 |
| undocumented-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 4 → 2 | 2 → 0 | 2 → 0 | 51.21 → 23.62 | 43,617 → 28,203 | 3,142 → 841 |
| Total | 18/20 → 20/20 | 4/20 → 20/20 | 4/20 → 20/20 | 59 → 20 | 39 → 0 | 5 → 0 | 841.54 → 294.04 | 750,631 → 378,552 | 39,800 → 11,514 |

The baseline lacked the new options. Its four accepted routes were the
direct caller questions. One CLI answer omitted the decision counts
and one MCP session switched to an unrelated question about a different
file. Two spelling answers also listed the comment and string. They
identified both as non-code, so the three code roles counted as correct.

The first candidate answered all twenty correctly with 19 accepted
routes. It made 21 calls including one extra call, with zero full reads,
in 348.81 seconds and used 393,020 input and 15,439 output tokens.
The nested MCP owner question prefixed the working directory to the
file, then searched the entire project. The two MCP owner questions
took three calls, 42.89 seconds, 60,125 input and 1,592 output tokens.

The final instructions repeat the supplied path verbatim and keep
single-file searches on that file. All twenty original attempts on
this version used one request each. Input fell by 49.6% against the
baseline. The following [fresh owner prompts](../../tests/fixtures/inspection-variants.json)
also passed from both directories.

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| filtered-mcp | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 5 → 2 | 3 → 0 | 0 → 0 | 43.98 → 30.75 | 80,526 → 47,125 | 1,735 → 994 |
| filtered-cli | 2/2 → 2/2 | 0/2 → 2/2 | 0/2 → 2/2 | 6 → 2 | 4 → 0 | 0 → 0 | 53.66 → 35.08 | 53,073 → 28,943 | 3,625 → 1,943 |
| Total | 4/4 → 4/4 | 0/4 → 4/4 | 0/4 → 4/4 | 11 → 4 | 7 → 0 | 0 → 0 | 97.64 → 65.83 | 133,599 → 76,068 | 5,360 → 2,937 |

### Shared controls

| Task and transport | Answers | Routes | Both | Calls | Extra | Reads | Seconds | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| partial-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.77 → 34.90 | 43,713 → 47,067 | 1,866 → 1,328 |
| partial-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 28.40 → 32.91 | 26,346 → 28,624 | 1,248 → 1,747 |
| clipped-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 27.84 → 26.81 | 43,304 → 46,773 | 814 → 673 |
| clipped-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 23.86 → 24.89 | 26,296 → 28,072 | 880 → 890 |
| empty-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 26.67 → 26.41 | 43,147 → 46,653 | 691 → 646 |
| empty-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 22.77 → 21.81 | 26,088 → 27,804 | 771 → 694 |
| ambiguous-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 29.36 → 30.04 | 43,443 → 46,993 | 977 → 978 |
| ambiguous-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 27.13 → 25.73 | 26,670 → 28,209 | 1,270 → 1,077 |
| overview-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 37.48 → 35.82 | 43,550 → 46,933 | 1,785 → 1,713 |
| overview-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 40.90 → 31.73 | 26,359 → 28,161 | 1,823 → 1,601 |
| read-mcp | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 37.55 → 33.96 | 54,797 → 58,456 | 954 → 1,013 |
| read-cli | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 2 → 2 | 36.32 → 50.09 | 37,910 → 39,921 | 1,335 → 3,177 |
| root-explicit | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 2 → 2 | 0 → 0 | 0 → 0 | 29.00 → 27.51 | 45,152 → 48,857 | 1,012 → 950 |
| root-mismatch | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 4 → 4 | 0 → 0 | 0 → 0 | 28.60 → 28.28 | 67,941 → 73,334 | 1,047 → 1,209 |
| denied-denied | 2/2 → 2/2 | 2/2 → 2/2 | 2/2 → 2/2 | 0 → 0 | 0 → 0 | 0 → 0 | 19.84 → 20.12 | 21,179 → 22,947 | 478 → 450 |
| Total | 30/30 → 30/30 | 30/30 → 30/30 | 30/30 → 30/30 | 30 → 30 | 0 → 0 | 4 → 4 | 456.49 → 451.01 | 575,895 → 618,804 | 16,951 → 18,146 |

Both versions passed all 30 shared controls. The final version used
42,909 more input tokens (7.5%) across these sessions. The longer
instructions and MCP descriptions also reach sessions asking unrelated
questions. The four full reads were explicit controls. One nested CLI
read correctly supplied the only public signature and also described the
function body in a sentence. It counted as correct on the signature
question. Both mismatch sessions waited for the server response before
using the CLI. With CLI-only instructions and no shell, both sessions
stopped without calling another tool.

For the final skill the median input for an outline was 23,466.5 tokens
over MCP and 14,080.5 over CLI. The corresponding full-read medians were
29,228 and 19,960.5. Each median covers only two sessions. These small
paired samples illustrate the measured costs and failure modes. They
cannot guarantee routing for other projects or clients.

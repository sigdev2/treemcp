# Project requirements

| Area | Required behavior | Current status |
| --- | --- | --- |
| Language and Qt | C++20, Qt Core only | Implemented |
| Parser dependencies | Embedded, pinned Tree-sitter and compiled grammars | Nine compiled languages, including separate TypeScript and TSX grammars |
| Search language | Tree-sitter S-expression queries | Single and batch compilation, validation and execution |
| Protocol | stdio, UTF-8 NDJSON, JSON-RPC, one stdout writer | MCP 2025-11-25 on Windows and POSIX |
| Tools | languages, query_validate, syntax_tree, structural_search, batch_search | All five available |
| Freshness | Fresh file reads and trees per request | Implemented for single and batch searches |
| Persistence | No workspace cache, state files or runtime logs on disk | No such runtime behavior |
| File access | Immutable root, secure handles, coherent reads | Implemented on Windows and POSIX |
| Scheduling | Bounded admission, fair workers and aggregate batch budgets | Request and cost limits, shared workers, alternating FIFO queues |
| Cancellation | Cooperative cancellation, deadlines and child cleanup | Implemented for queued and running single and batch searches |
| Results | Bounded, precise ranges and deterministic sorted selection | Single-file ranges and deterministic batch top-K implemented |
| Client integration | OpenCode v2 skill and configuration | [2.1.4 standalone direct tools](../integrations/opencode-v2.md) |

## Acceptance groups

The [release acceptance criteria](../development/acceptance.md) group the checks below.
The [verification record](../development/release-evidence.md) identifies the suites, platforms and results for each group.

- [Freshness and persistence](../development/acceptance.md#freshness-and-persistence):
  fresh results after edits/deletions, no retained request data and no runtime writes.
- [Protocol](../development/acceptance.md#protocol): version conformance, interleaved
  requests, clean stdout, malformed input, cancellation and shutdown.
- [Filesystem safety](../development/acceptance.md#filesystem-safety): path boundaries,
  handle validation, replacement races, regular files and coherent reads.
- [Batch search](../development/acceptance.md#batch-search): equivalent results,
  shared reads/parses, item isolation, deterministic limits and fair scheduling.
- [OpenCode integration](../development/acceptance.md#opencode-integration): discovery,
  actual tool calls, correct tool selection and failure handling with a pinned client.
- [Performance and hardening](../development/acceptance.md#performance-and-hardening):
  correctness-checked benchmarks, sanitizers, fuzzing and sustained concurrent load.

## Stable batch-limit contract

Set `--max-batch-queries N` on the server command line to admit 1 through N
queries per batch. N defaults to 16 and accepts integers from 1 through 64.
The limit is fixed for the process lifetime. MCP discovery advertises N on
both input `queries` and output `items`. MCP calls and one-shot CLI calls
validate against the same active schema. A request above N fails as a tool
error before admission. The aggregate query-text limit is 256 KiB at every N.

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
| Freshness and persistence | All tools operate in read-only directories. File calls use the ID issued by `check_workspace`. Repeated calls see edits and deletions. The process writes only protocol output and native synchronization events during the trace, starts no child and opens no socket. Request allocations are freed after the reply is released. | `workspace.read-only`, Release process traces, Linux ASan `search.request-cleanup` and `protocol.session-memory` |
| Project selection | Compare project MCP, multi-project MCP and one-shot CLI with a nested working directory and known captures. Check project-relative ignores, disallowed paths, cross-session IDs, release during search, cancellation, EOF, directory replacement and races for the last registry slot. | `workspace.stdio`, `scheduler.stdio`, `scheduler.stdio-gates`, `search.cli` and SDK schema checks |
| Wire protocol | Handshake and schemas match the pin. Correlate 1,000 interleaved IDs. Recover from malformed input, cancel queued and running work, suppress unpublished replies and shut down with work outstanding. | `protocol.decoder`, `protocol.stdio`, `scheduler.stdio`, `scheduler.publication`, `search.cli`, SDK 1.26.0 |
| Filesystem boundary | Reject escaping paths and swapped links/junctions. Validate opened handles, retry one changed read, check ignore rules, hidden/binary files, overlapping paths and traversal bounds. | `workspace.stdio`, `workspace.entry-replacement`, `workspace.changed-read`, `workspace.ignore`, Git fixture comparison, Linux `workspace.traversal-limits` |
| Batch results | Compare 16 queries over 1,000 files and two over 10,000 with independent singles and known captures. Verify one read per unique file and one parse per file/grammar, even with overlapping paths. Invalid request structures fail before reads and invalid items leave valid items usable. | `batch.corpus`, `batch.correctness`, Linux `batch.shared-work` |
| Budgets and scheduling | Require identical bounded selection at 1/2/4/8 workers. Check partial results, full wire bytes, deadlines, cancellation, cleanup, overload recovery and interactive progress. | `batch.correctness`, `scheduler.workers`, `scheduler.stdio`, Linux `search.parallel-order` |
| Client integration | Discover the skill, call the intended tools, verify locations and handle partial results, rejected paths and fallback. | `search.queries` for shipped queries, [OpenCode scenarios](#opencode) for real-client calls |
| Hardening, performance and supply chain | Run sanitizers, seeded fuzzing and the short Linux soak. Compare equal search workloads against a correctness oracle. Verify the archive inventory, provider notices, threat review, signature and package in a clean runtime. | [Benchmarks](search-performance.md), [dependency audit](dependencies.md), [security review](security.md#release-package-review), [publication](publication.md) |

Each CI artifact `ci-<preset>` records the revision and toolchain, inventory,
CTest JUnit results (`ci/results.xml`) and test logs. Release jobs also retain
SDK and Git comparisons, loaded libraries, trace verdicts and native logs.
Record dated candidate and published-archive results separately. [Release evidence](release-evidence.md)

## Reproduce individual checks

Run from the checkout with the binary's runtime libraries available.

| Check | Prerequisites and command |
| --- | --- |
| SDK | Install `mcp==1.26.0` in a development environment. Run `python tests/check_sdk.py <binary>`. |
| UNC project selection | On Windows, set `TREEMCP_UNC_TEST_DIR` to a writable directory on a configured UNC share before running `workspace.stdio`. |
| Ignore behavior | Run `python -B tests/check_ignore.py <binary> --git`. The committed fixtures also run offline in CTest. |
| Process trace | Run `python -B tests/check_process_trace.py <binary> <new-output-dir>`. Linux needs strace and setpriv for root. Windows needs `--nttrace <path-to-NtTrace64.exe>` and the matching NtTrace.cfg beside it. [NtTrace 1.1](https://github.com/rogerorr/NtTrace/releases/tag/v1.1) |
| Coverage | Configure a fresh Debug tree with `-DCMAKE_CXX_FLAGS=--coverage -fprofile-update=atomic` as one CMake argument. Build, run all CTest suites, then run `python scripts/test-coverage.py <build-dir> --missed` with matching gcov. Platform and compiler affect the denominator. |

## OpenCode

Use Python 3, Git, OpenCode 2.1.4, a tool-capable local OpenAI-compatible endpoint
and POSIX shell syntax (Git Bash on Windows). Run the scenario driver against
either a checkout binary or the extracted package. For a checkout omit
`--package-root`. Use `--project-routing-only` to run the two cases with a live
server that matches or serves a different project. [Scenario driver](../../tests/check_opencode.py) · [Fixture](../../tests/fixtures/opencode)

```sh
python tests/check_opencode.py /path/to/bin/treemcp \
  --client /path/to/opencode --base-url http://127.0.0.1:8080/v1 --model local-model \
  --package-root /path/to/extracted-package
```

Inspect tool names, arguments and captures in the trace. The C validation
case sends `(missing_node)` and expects an unknown node at byte offset 1.
For file calls, the driver checks that the project probe comes first and that
the search uses its ID. For CLI fallback, it checks the guide read, the
absolute root passed to the shell and the selected project's marker. The same
driver can present an older catalog, disconnect, or supply malformed and stale
IDs while keeping file calls on the real server. The
v1.0.0 qualification results describe the five-tool server and its original
fallback scenarios. [Qualification results](release-evidence.md#opencode-scenarios)

## Sanitizers and fuzzing

- **ASan/UBSan:** use the `linux-asan` configure, build and test presets. The vendored parsers are instrumented.
- **TSan:** use `linux-tsan` with Qt Core 6.4.1 built under Clang 15 TSan so Qt synchronization is visible. Supply the instrumented build in `CMAKE_PREFIX_PATH` and the ordinary kit in `QT_HOST_PATH`. Use the CI fork-based Qt process launcher and run `setarch "$(uname -m)" -R ctest --preset linux-tsan` for the LLVM shadow mapping.
- **Fuzzing:** configure and build `linux-fuzz` with Clang 15, then run `python3 -B scripts/fuzz-smoke.py build/linux-fuzz build/fuzz-smoke`. CI exercises RPC, workspace and query targets for 15 seconds per change or 900 seconds on the weekly schedule. Save a failing input, minimize it and add it under `tests/fuzz/regressions/<rpc|workspace|query>/` for replay.

## Soak

CI runs a 30-second smoke test against Linux Release. The separate
[Five-hour search soak](../../.github/workflows/soak.yml) runs only on manual
dispatch. In GitHub Actions, select **Five-hour search soak** → **Run workflow**
and choose `main`, or use the GitHub CLI.

```sh
gh workflow run soak.yml --ref main
```

The job skips other branches and tags. If `main` has advanced by checkout,
start a new run. The job builds Linux Release from the selected commit and
then runs the workload for five continuous hours. To reproduce it locally
from the same checkout, use a fresh output path.

```sh
python3 -B scripts/soak-search.py build/linux-release/treemcp \
  --revision "$(git rev-parse HEAD)" --seconds 18000 --interval 60 --output build/soak.jsonl
```

The workload overlaps batch admission, overload, cancellation, edits and fresh
searches with seed 7303. Each round has 45 seconds. After the first 60 seconds
peak RSS may grow by at most 64 MiB. Check progress in the job log and keep
`soak.jsonl` from the `soak-<commit>-<attempt>` artifact for the revision, binary
hash, round counts, latency, RSS and shutdown records. Acceptance requires
clean shutdowns and a final `end` event with `passed: true` after at least
18,000 seconds.
[Post-release work](roadmap.md#after-the-100-release)

# Developer guide

| Task | Reference |
| --- | --- |
| Set up a build, run CTest or stage an archive | [Requirements and presets](build.md) |
| Change scheduling, memory limits, selection or graph traversal | [Architecture and trade-offs](architecture.md) |
| Change a tool or client | [MCP contract](protocol.md) · [User-facing behavior](../user/tools.md) · [Schemas](../../schemas) |
| Change a grammar, parser or library | [Dependency updates](dependencies.md) · [Language rules](languages.md) |
| Review a file access or isolation change | [Workspace and security boundaries](security.md) |
| Submit a change | [C++ conventions](style.md) · [Contributing](../../CONTRIBUTING.md) |
| Verify a change or qualify a release | [Tests, coverage and soak](testing.md) · [Client evaluation](clients.md) |
| Measure latency, throughput or memory | [Benchmark methods and thresholds](search-performance.md) |
| Prepare packages, sign a release or deploy the site | [Publication](publication.md) |

Keep logs, raw measurements, review notes and plans in ignored `.local/docs/`.
Use synthetic code, project-relative paths and placeholders in public examples.

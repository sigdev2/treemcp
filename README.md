<h1 align="center">
  <img src="assets/TreeMCP-logo.png" alt="TreeMCP" width="480">
</h1>

TreeMCP finds code by its syntax. Start with a [repository map](docs/user/tools.md#map-a-repository)
or [trace imports between modules](docs/user/tools.md#trace-module-dependencies).
From an MCP client or the terminal, you can
[filter declarations](docs/user/tools.md#find-definitions-by-name),
[locate identifier occurrences](docs/user/tools.md#find-identifier-occurrences),
[find missing documentation](docs/user/tools.md#inspect-documentation),
[inspect syntax at a byte position](docs/user/tools.md#inspect-a-syntax-node)
or search for several patterns across the same files. [Outline a file](docs/user/tools.md#outline-a-file) to see signatures
and locations, [read selected implementations](docs/user/tools.md#read-a-declaration)
or [trace callers or callees](docs/user/tools.md#trace-callers-and-callees)
from a definition. [Find related tests and review change impact](docs/user/tools.md#find-related-tests)
using call sites and shortest paths. [Measure function complexity](docs/user/tools.md#measure-source-code)
for a review or [explain a query](docs/user/tools.md#explain-a-query)
before running it. Searches run locally and pick up edits on the next call.

Supported languages are C, C++, Rust, Python, JavaScript (including JSX),
TypeScript, TSX, Go, Java, Ruby, Kotlin, Swift, PHP, Haskell, Zig and C#.
See the [grammar guide](docs/user/tools.md#grammar-selection) for file
extensions, supported declarations and the limits of call resolution.

## Install

This branch documents **1.1.0**. Check `treemcp --version` after installation.
For 1.0.0 use the [1.0.0 guide](https://github.com/sigdev2/treemcp/blob/v1.0.0/docs/README.md).
To try the new search commands before upgrading, [build this checkout](docs/development/build.md).

[Install TreeMCP on Windows, Linux or WSL](docs/user/install.md), then run
`treemcp call languages` to check your installation. To use it with an AI
assistant, configure TreeMCP as a local stdio server and point it at your project.
[First search and MCP setup](docs/user/README.md) · [OpenCode setup](docs/user/opencode.md)

## [Documentation](docs/README.md)

- [User guide](docs/user/README.md) — installation, MCP and CLI examples, search tools and results.
- [Developer guide](docs/development/README.md) — requirements, source builds, design decisions, tests, benchmarks and releases.

[MIT License](LICENSE)

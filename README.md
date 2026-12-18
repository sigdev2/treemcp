<h1 align="center">
  <img src="assets/TreeMCP-logo.png" alt="TreeMCP" width="480">
</h1>

TreeMCP finds code by its syntax. From an MCP client or the terminal, you can
[find definitions by name](docs/user/tools.md#find-definitions-by-name),
[inspect syntax at a byte position](docs/user/tools.md#inspect-a-syntax-node)
or search for several patterns across the same files. [Outline a file](docs/user/tools.md#outline-a-file) to see signatures
and locations, then [trace callers or callees](docs/user/tools.md#trace-callers-and-callees)
from a definition. [Measure function complexity](docs/user/tools.md#measure-source-code)
for a review or [explain a query](docs/user/tools.md#explain-a-query)
before running it. Searches run locally and pick up edits on the next call.

Supported languages are C, C++, Rust, Python, JavaScript (including JSX),
TypeScript, TSX, Go and Java.

## Install

[Install TreeMCP on Windows, Linux or WSL](docs/user/install.md), then run
`treemcp call languages` to check your installation. To use it with an AI
assistant, configure TreeMCP as a local stdio server and point it at your project.
[First search and MCP setup](docs/user/README.md) · [OpenCode setup](docs/user/opencode.md)

## [Documentation](docs/README.md)

- [User guide](docs/user/README.md) — installation, MCP and CLI examples, search tools and results.
- [Developer guide](docs/development/README.md) — requirements, source builds, design decisions, tests, benchmarks and releases.

[MIT License](LICENSE)

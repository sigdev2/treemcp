# TreeMCP

**Structural code search for your terminal and AI assistant.**
Find a definition, follow its callers and see which tests reach it.

[**Install or update TreeMCP 2.0.0**](docs/user/install.md#use-an-installer) · [Quick start](#quick-start) · [Documentation](#documentation)

## Explore your code

TreeMCP runs on Windows x64 and Linux x86-64, including WSL. Use the
standalone CLI or connect an MCP client over stdio.

- **Map a project.** Explore entry points and imports across [16 grammars](docs/user/tools.md#grammar-selection), including C++, Python, TypeScript, Rust and Go.
- **Follow a change.** Trace calls, inspect affected files and find tests that reach a function through helpers.
- **Read selected code.** Compare outlines, fetch a method body or search for several syntax patterns in one pass.

TreeMCP reads your current files locally. It builds no index, writes nothing
to the project and sends no code over the network. Your client controls
what reaches a model.

## Quick start

Check for [release v2.0.0](https://github.com/sigdev2/treemcp/releases?q=tag%3Av2.0.0).
Once available, install or update with one command for
[Windows PowerShell](docs/user/install.md#windows-x64) or
[Linux and WSL](docs/user/install.md#linux-x86-64-and-wsl).
Before publication, [build from source](docs/user/install.md#build-from-source).
Check that `treemcp --version` prints `treemcp 2.0.0`.

From your project root, map the repository and inspect a file.
Replace `src/worker.py` with a file in your project.

```sh
treemcp search repository_map --scope .
treemcp search outline --file src/worker.py
```

The map lists languages, entry points and frequently imported files.
The outline shows declarations and signatures.

### Ask an AI assistant

[Connect an MCP client](docs/user/README.md#connect-an-mcp-client) or follow
the [OpenCode setup](docs/user/opencode.md#install-in-a-project) for PowerShell
and Bash. Try a request like this in your project.

> Use TreeMCP to list the entry points in this project and the three most frequently imported files.

## Documentation

| Task | Guides |
| --- | --- |
| Search a project | [First search](docs/user/README.md) · [CLI and MCP reference](docs/user/tools.md) · [OpenCode](docs/user/opencode.md) |
| Verify a build | [Tests and coverage](docs/development/testing.md) · [Client evaluation](docs/development/clients.md) · [Benchmarks](docs/development/search-performance.md) |
| Work on TreeMCP | [Developer guide](docs/development/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) |

## Licenses

TreeMCP is built with C++20, Qt Core, Tree-sitter, yyjson and CMake.
The project uses the [MIT license](LICENSE). [Third-party components](docs/development/dependencies.md#reference-package-audit) retain their own licenses. Release archives include the applicable notices.

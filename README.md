<h1 align="center">
  <img src="assets/TreeMCP-logo.png" alt="TreeMCP" width="420">
</h1>

**Structural code search for your terminal and AI assistant.**
Find a definition, follow its callers and see which tests reach it.

[**Install TreeMCP 2.0.0**](docs/user/install.md) · [Quick start](#quick-start) · [Documentation](#documentation)

## Explore your code

TreeMCP runs on Windows x64 and Linux x86-64, including WSL. Use the
standalone CLI or connect an MCP client over stdio.

- **Start with the map.** Explore entry points and imports across [16 grammars](docs/user/tools.md#grammar-selection), including C++, Python, TypeScript, Rust and Go.
- **Read just enough.** Compare file outlines, fetch selected functions or ask for several patterns in one pass.
- **Search the latest edits.** No index to build. TreeMCP reads files locally without writing to your project or sending code over the network. Your client controls what reaches a model.

Built with **C++20**, Qt Core, Tree-sitter, yyjson and CMake.

## Quick start

[Build from source](docs/user/install.md#build-from-source) or use a
[verified installer](docs/user/install.md#use-an-installer) once the release is available.
Check that `treemcp --version` prints `treemcp 2.0.0`.

From your project root, map the repository and inspect a file.
Replace `src/worker.py` with a file in your project.

```sh
treemcp search repository_map --scope .
treemcp search outline --file src/worker.py
```

For **OpenCode**, merge the [server entry](integrations/opencode-v2/opencode.json) into `opencode.json`. You can also install the optional [structural-search skill](docs/user/opencode.md). On Linux or WSL, start a session from the project root with `treemcp` on `PATH`. [PowerShell setup](docs/user/opencode.md#install-in-a-project)

```bash
export TREEMCP_EXECUTABLE="$(command -v treemcp)"
export TREEMCP_PROJECT_ROOT="$PWD"
opencode
```

> Use TreeMCP to list the entry points in this project and the three most frequently imported files.

> Use TreeMCP to find tests that call Worker.refresh in src/worker.py, including calls through helpers. Show each path.

## Documentation

| Task | Guides |
| --- | --- |
| Search a project | [First search](docs/user/README.md) · [CLI and MCP reference](docs/user/tools.md) · [OpenCode](docs/user/opencode.md) |
| Verify a build | [Tests and coverage](docs/development/testing.md) · [Client evaluation](docs/development/clients.md) · [Benchmarks](docs/development/search-performance.md) |
| Work on TreeMCP | [Developer guide](docs/development/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) |

## Licenses

TreeMCP uses the [MIT license](LICENSE). [Third-party components](docs/development/dependencies.md#reference-package-audit) retain their own licenses. Release archives include the applicable notices.

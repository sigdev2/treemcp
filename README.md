<h1 align="center">
  <img src="assets/TreeMCP-logo.png" alt="TreeMCP" width="420">
</h1>

**Structural code search for your terminal and AI assistant.**
Find a definition, follow its callers and see which tests reach it.

[**Download latest release**](https://github.com/sigdev2/treemcp/releases/latest) · [Stable v1.0.0](https://github.com/sigdev2/treemcp/releases/tag/v1.0.0) · [Quick start](#quick-start) · [Documentation](#documentation)

## What's in 1.1.0

This guide covers **TreeMCP 1.1.0** for Windows x64 and Linux x86-64,
including WSL. Using 1.0.0? See the [custom query examples](https://github.com/sigdev2/treemcp/blob/v1.0.0/docs/reference/tools.md#example) for that version.

- **Start with the map.** Explore entry points and imports across [16 grammars](docs/user/tools.md#grammar-selection), including C++, Python, TypeScript, Rust and Go.
- **Read just enough.** Compare file outlines, fetch selected functions or ask for several patterns in one pass.
- **Search the latest edits.** No index to build. TreeMCP reads files locally without writing to your project or sending code over the network. Your client controls what reaches a model.

Built with **C++20**, Qt Core, Tree-sitter, yyjson and CMake. Use the standalone CLI or connect over MCP stdio.

## Quick start

For **1.0.0**, [download and verify the archive](docs/user/install.md#stable-download), then extract it in a new directory.

| Windows PowerShell | Linux / WSL |
| --- | --- |
| `Expand-Archive treemcp-1.0.0-win64.zip -DestinationPath .` | `tar -xzf treemcp-1.0.0-Linux.tar.gz` |

Add the extracted `bin` directory to `PATH` and run `treemcp call languages`.

For **1.1.0**, [build from dev](docs/user/install.md#build-110-from-source) until the release is available. With a [verified installer](docs/user/install.md#install-110), run `.\install.ps1` in PowerShell or `bash ./install.sh` in Bash. Choose the optional **structural-search** skill for OpenCode.

With **1.1.0** on `PATH`, try a map and a file outline from your project root. Replace `src/worker.py` with a file in your project.

```sh
treemcp search repository_map --scope .
treemcp search outline --file src/worker.py
```

For **OpenCode**, merge the [server entry](integrations/opencode-v2/opencode.json) into `opencode.json`. In Linux or WSL, start a session from the project root with the installed command on `PATH`. [PowerShell and skill setup](docs/user/opencode.md)

```bash
export TREEMCP_EXECUTABLE="$(command -v treemcp)"
export TREEMCP_PROJECT_ROOT="$PWD"
opencode
```

> Use TreeMCP to list the entry points in this project and the three most frequently imported files.

> Use TreeMCP to find tests that call Worker.refresh in src/worker.py, including calls through helpers. Show each path.

## Tested with

| Check | Result on development builds |
| --- | --- |
| OpenCode 2.7.0 · Mistral 5 Nano · Windows | 22/22 integration scenarios passed across direct MCP and CLI via Git Bash. |
| [Batch search](https://github.com/sigdev2/treemcp/actions/runs/51128998440) · Linux Release · 4 workers | Two queries took **10.9 ms median** over 1,000 synthetic files and **81.3 ms** over 10,000 (p95 **91.6 ms**). Each size had 97 samples. |
| [Mixed](https://github.com/sigdev2/treemcp/actions/runs/51004397164), [single-session](https://github.com/sigdev2/treemcp/actions/runs/51128998440) and [classic](https://github.com/sigdev2/treemcp/actions/runs/51222209972) soak tests | Five hours each on Linux at `3021245`. **2,013,427 rounds** and 566 clean process exits. The batch timings above come from the single-session run. |
| [Coverage](https://github.com/sigdev2/treemcp/blob/dev/docs/development/testing.md#coverage) · Ubuntu 22.04 · GCC 11 Debug | 44/44 CTest suites passed at `5b608c0`. gcov covered **96.21%** of executable lines and **82.93%** of non-throw branch outcomes in `src/`. |

## Documentation

[User guide](docs/user/README.md) · [Search examples](docs/user/tools.md) · [OpenCode](docs/user/opencode.md) · [Developer guide](https://github.com/sigdev2/treemcp/blob/dev/docs/development/README.md) · [Contributing](https://github.com/sigdev2/treemcp/blob/dev/CONTRIBUTING.md) · [Security](https://github.com/sigdev2/treemcp/security/policy)

## Licenses

TreeMCP uses the [MIT license](LICENSE). [Third-party components](https://github.com/sigdev2/treemcp/blob/dev/docs/development/dependencies.md#reference-package-audit) retain their own licenses. Release archives include the applicable notices.

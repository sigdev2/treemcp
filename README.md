<h1 id="treemcp" align="center"><img src="assets/TreeMCP-logo.png" alt="TreeMCP" width="420"></h1>

**Structural code search for your terminal and AI assistant.**
TreeMCP finds definitions, follows calls and shows which tests reach the code you plan to change.

[**Download TreeMCP 2.0.0**](https://github.com/sigdev2/treemcp/releases/tag/v2.0.0) · [Windows x64 ZIP](https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-win64.zip) · [Linux x86-64 / WSL tar.gz](https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-Linux.tar.gz) · [Quick start](#quick-start) · [Benchmarks](#benchmarks-and-tests)

## Why TreeMCP?

- **Explore a project.** Map entry points and imports across [16 grammars](docs/user/tools.md#grammar-selection), including Python, C++, TypeScript, Rust and Go.
- **Keep prompts small.** Compare signatures across files, then read just the method you need.
- **Check a change.** Trace calls from tests through helpers to a function. See which calls are ambiguous or unresolved.

Use the standalone CLI or connect an MCP client over stdio. Searches read
your current files locally, without indexing, modifying the project or
making network requests. Your client controls what the model receives.

**Stack** · C++20 · Qt 6 Core · Tree-sitter · yyjson · CMake

## Quick start

### Install or update

Run the command for your platform from the project root. It checks the
installer’s SHA-256 before running it. For a project-local OpenCode skill,
create `.opencode/` first and choose `.opencode/skills` in the menu.
Press Enter to skip the skill.

<details>
<summary><strong>Windows x64 · PowerShell 5.1</strong></summary>

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $expected = 'f36b37bdc8652a46c44c82e254ca57f9912f7963f97e11b73ea6182f62452b90'
    $file = [IO.Path]::GetTempFileName()
    try {
        Invoke-WebRequest -UseBasicParsing 'https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-install.ps1' -OutFile $file
        $bytes = [IO.File]::ReadAllBytes($file)
        if ((Get-FileHash -InputStream ([IO.MemoryStream]::new($bytes)) -Algorithm SHA256).Hash -ne $expected) { throw 'Installer mismatch' }
        & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($bytes)))
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
}
```

</details>

<details>
<summary><strong>Linux / WSL · Bash · glibc 2.35+</strong></summary>

```bash
(
  file=$(mktemp) || exit 1
  trap 'rm -f -- "$file"' EXIT
  expected=14e7b316a9aa409fc91d6961b0705fc2e3f14c0d3e1a282abab464a60f6eaa9e
  curl -q -fsSL --proto '=https' --proto-redir '=https' \
    'https://github.com/sigdev2/treemcp/releases/download/v2.0.0/treemcp-2.0.0-install.sh' -o "$file" &&
    printf '%s  %s\n' "$expected" "$file" | sha256sum --check --strict - &&
    bash "$file"
) && { [[ $PATH == "$HOME/.local/bin:"* ]] || export PATH="$HOME/.local/bin:$PATH"; }
```

</details>

[Requirements and upgrades](docs/user/install.md) · [Verify an archive](docs/user/install.md#verify-downloaded-packages) · [Build from source](docs/user/install.md#build-from-source)

### Search from the terminal

In a new terminal, check that `treemcp --version` prints `treemcp 2.0.0`.
Run these commands from your project root. Replace `src/worker.py` with a
path from the map to see that file’s declarations and signatures.

```sh
treemcp search repository_map --scope .
treemcp search outline --file src/worker.py
```

### Connect OpenCode

Copy [opencode.json](integrations/opencode-v2/opencode.json) to the project root.
If you already have one, merge only `mcp.servers.treemcp`.
Run the block below from that directory in each new terminal. Choose a model
that supports tool calls.

<details>
<summary><strong>Windows · PowerShell</strong></summary>

```powershell
$env:TREEMCP_EXECUTABLE = (Get-Command treemcp.exe).Source.Replace('\', '/')
$env:TREEMCP_PROJECT_ROOT = $PWD.Path.Replace('\', '/')
opencode
```

</details>

<details>
<summary><strong>Linux and WSL · Bash</strong></summary>

```sh
export TREEMCP_EXECUTABLE="$(command -v treemcp)"
export TREEMCP_PROJECT_ROOT="$PWD"
opencode
```

</details>

Try these prompts with the [structural-search skill](docs/user/install.md#optional-opencode-skill).
Substitute a method and file from your project.

> Use the structural-search skill to map this project with TreeMCP. List only the entry points and top imports reported by the map.

> Use TreeMCP to find tests that reach `Worker.refresh` in `src/worker.py`. Show the call path from each test, including helpers.

## Benchmarks and tests

Batching two identifier searches nearly halved elapsed time across **1,000
generated one-line Python files**. These [benchmark results](docs/development/search-performance.md#reproduce-the-measurements)
show the median of seven runs after two warmups with four workers.

| Platform | Two sequential calls | One batch |
| --- | ---: | ---: |
| Windows 10 · NTFS | 119.2 ms | **60.8 ms** |
| Ubuntu 22.04 · WSL2 · ext4 | 24.1 ms | **12.5 ms** |

| Check | Result |
| --- | --- |
| [OpenCode 2.7.0](docs/user/opencode.md) | On Windows 10 with Qwen4 35B-A3B, each prompt above took one TreeMCP call. |
| [Integration tests](docs/development/clients.md#opencode) | 22/22 scenarios passed on the Windows release package with low reasoning and 20/22 on a local build with reasoning off. |
| [Release tests](docs/development/testing.md#test-matrix) | 41/41 passed on Windows Server 2022 and 44/44 on Ubuntu 22.04. |
| [Coverage](docs/development/testing.md#coverage) | **96.28%** of executable lines and **82.84%** of non-throw branch outcomes in `src/` on Linux Debug with GCC 11. |
| [Endurance](docs/development/testing.md#soak) | Three five-hour Linux runs on earlier commit `3021245` completed 2,013,427 rounds with 566 clean shutdowns. |

## Documentation

[User guide](docs/user/README.md) · [CLI and MCP reference](docs/user/tools.md) · [OpenCode setup](docs/user/opencode.md) · [Other MCP clients](docs/user/README.md#connect-an-mcp-client)

[Developer guide](docs/development/README.md) · [Contributing](CONTRIBUTING.md) · [Issues](https://github.com/sigdev2/treemcp/issues) · [Security](SECURITY.md)

## Licenses

TreeMCP uses the [MIT license](LICENSE). [Third-party components](docs/development/dependencies.md#reference-package-audit)
retain their own licenses. The release archives include their notices.

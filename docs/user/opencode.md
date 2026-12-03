# OpenCode v2 integration

The project-local configuration and `structural-search` skill target **OpenCode
2.1.4**, standalone CLI sessions, direct MCP tools and stdio revision
`2025-11-25`. The server runs with the active project directory as its workspace.
[OpenCode 2.1.4 release](https://github.com/anomalyco/opencode/releases/tag/v2.1.4)

## Install in a project

1. Install the pinned CLI with `npm install -g @opencode/cli@2.1.4` and verify
   `opencode --version` reports `opencode v2.1.4`.
2. Install TreeMCP and set `TREEMCP_EXECUTABLE` in the shell that starts OpenCode. With the default installation, use `export TREEMCP_EXECUTABLE="$HOME/.local/bin/treemcp"` in Bash or `$env:TREEMCP_EXECUTABLE = "$env:LOCALAPPDATA\Programs\TreeMCP\bin\treemcp.exe"` in PowerShell. [Installation](install.md)
3. In the unpacked release, open `share/doc/treemcp/integrations/opencode-v2/`. In a source checkout, open `integrations/opencode-v2/`. Copy its entire `.opencode/skills/structural-search` directory into your project's `.opencode/skills/`, including `references/`. Check for an existing skill with the same ID. [Skill files](../../integrations/opencode-v2/.opencode/skills/structural-search)
4. Copy `opencode.json` into the project root. If you already have `opencode.json` or `opencode.jsonc`, merge the supplied `mcp.servers.treemcp` entry. Keep `codemode: false` for direct tools. [Project configuration](../../integrations/opencode-v2/opencode.json)
5. From the target project, run a session using a configured tool-capable model.

```sh
opencode run --standalone --format json "Use the structural-search skill. Find Python functions and classes in src."
```

In the session trace, look for `treemcp_structural_search` for one query or
`treemcp_batch_search` for several over the same files. If MCP is unavailable,
the skill reads its CLI guide and uses OpenCode's shell permission to run the
installed executable. A rejected workspace path is reported to the user.
Capture rows start at zero. Add one to get the editor line number.
[CLI guide](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md)

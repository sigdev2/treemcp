# OpenCode v2 integration

The project-local configuration and `structural-search` skill target **OpenCode
2.1.4**, standalone CLI sessions, direct MCP tools and stdio revision
`2025-11-25`. The shipped configuration uses the active project directory
as the server's workspace and defaults to `project` mode.
[OpenCode 2.1.4 release](https://github.com/anomalyco/opencode/releases/tag/v2.1.4)

## Install in a project

1. Install the pinned CLI with `npm install -g @opencode/cli@2.1.4` and verify
   `opencode --version` reports `opencode v2.1.4`.
2. Install TreeMCP and set `TREEMCP_EXECUTABLE` in the shell that starts OpenCode. With the default installation, use `export TREEMCP_EXECUTABLE="$HOME/.local/bin/treemcp"` in Bash or `$env:TREEMCP_EXECUTABLE = "$env:LOCALAPPDATA/Programs/TreeMCP/bin/treemcp.exe".Replace('\', '/')` in PowerShell. Use forward slashes throughout the Windows path so the configuration can expand the executable path correctly. [Installation](install.md)
3. Open `share/doc/treemcp/integrations/opencode-v2/` in the release directory or `integrations/opencode-v2/` in a source checkout. If you [installed the skill with the script](install.md#optional-opencode-skill), continue to step 4. For manual installation, copy the entire `.opencode/skills/structural-search` directory into your project's `.opencode/skills/`, including `references/`. Check for an existing skill with the same ID. [Skill files](../../integrations/opencode-v2/.opencode/skills/structural-search)
4. Copy `opencode.json` into the project root. If you already have `opencode.json` or `opencode.jsonc`, merge the supplied `mcp.servers.treemcp` entry. Keep `codemode: false` for direct tools. [Project configuration](../../integrations/opencode-v2/opencode.json)
5. From the target project, run a session using a configured tool-capable model.

```sh
opencode run --standalone --format json "Use the structural-search skill. Find Python functions and classes in src."
```

In the trace, look for `treemcp_check_workspace` before the first file call.
The example above uses `treemcp_batch_search` for two patterns over the same
files. One pattern uses `treemcp_structural_search`. For an API overview,
expect `treemcp_file_skeleton`. To trace a method chosen from the outline,
the skill passes its qualified name and starting byte to `treemcp_call_graph`.
Rows start at zero. Add one to get the editor line number.
[Worked MCP examples](../../integrations/opencode-v2/.opencode/skills/structural-search/references/workflows.md)

If the server serves another project, disconnects or lacks a required tool,
the skill reads its [CLI guide](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md)
and uses OpenCode's shell permission to run the configured executable with
the editor's project root. Check errors, rejected paths, query diagnostics
and partial results stay on the current transport.

On Windows, set `OPENCODE_GIT_BASH_PATH` to the full path of Git Bash
when using the Bash examples with OpenCode.

## Serve one project or a shared directory

Set the `mcp.servers.treemcp` entry to one of these configurations. The server
command uses the interpreter's filesystem, so use paths appropriate to its host.

| Server | `command` |
| --- | --- |
| One project using OpenCode's project directory | `["{env:TREEMCP_EXECUTABLE}", "--workspace-root", "."]` |
| One project that searches `docs` and skips `vendor` | `["{env:TREEMCP_EXECUTABLE}", "--workspace-root", ".", "--remove-ignore-dir", "docs", "--add-ignore-dir", "vendor"]` |
| Projects under one shared directory | `["{env:TREEMCP_EXECUTABLE}", "--workspace-root", "G:/projects", "--workspace-mode", "multi-project"]` |

Keep `cwd` set to `"."` and `codemode` set to `false` in these entries. The
shared server can select a directory such as `G:/projects/team/treemcp`.
The skill checks the root that owns the task when the editor has several
projects open.

Pass the configured directory exclusion options to each CLI fallback call
to reproduce the server's settings. [Directory exclusions](tools.md#directory-exclusions)

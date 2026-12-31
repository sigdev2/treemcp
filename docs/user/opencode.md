# Connect OpenCode to TreeMCP

## Install in a project

1. [Install TreeMCP](install.md) and check `treemcp --version` in a new terminal.
2. For guided searches, choose **structural-search** in the [installer menu](install.md#optional-opencode-skill). To install it manually, copy the entire [skill directory](../../integrations/opencode-v2/.opencode/skills/structural-search) into `.opencode/skills/` in the project. Keep its `references` folder.
3. Copy [opencode.json](../../integrations/opencode-v2/opencode.json) to the project root. If the file already exists, merge just `mcp.servers.treemcp`. The example uses direct tools with `codemode` disabled.
4. Start OpenCode **from that project root** in the same terminal where you set the variables below. Choose a model that can call tools.

Both files ship under `share/doc/treemcp/integrations/opencode-v2` in the archive.

**Upgrading an existing project?** If the server command ends in
`"--workspace-root", "."`, replace the dot with `"{env:TREEMCP_PROJECT_ROOT}"`.
Keep your other servers and permissions. Set both variables below, restart
OpenCode and [update any existing skill](install.md#updating-the-skill).

**PowerShell**

```powershell
$env:TREEMCP_EXECUTABLE = (Get-Command treemcp.exe).Source.Replace('\', '/')
$env:TREEMCP_PROJECT_ROOT = $PWD.Path.Replace('\', '/')
opencode
```

**Linux or WSL**

```sh
export TREEMCP_EXECUTABLE="$(command -v treemcp)"
export TREEMCP_PROJECT_ROOT="$PWD"
opencode
```

Use PowerShell to launch a Windows client and a Linux shell for a Linux
client. Set the variables again when opening a new terminal or switching
projects. The client starts the server automatically.

## Try a request

Replace paths and names with ones in your project.

> Use the structural-search skill to list the Python functions and classes in src. Show file names and line numbers.

> Use TreeMCP to compare the signatures in src/worker.py and src/task.py. Read only the implementation of Worker.refresh.

A direct search appears as `treemcp_symbol_search`. Check the paths in the
result. You can also [use the CLI](README.md#first-search-from-the-terminal)
without a server entry if the client has permission to run the command.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| No TreeMCP tools | Verify both variables in the launching shell, the server entry and the executable path. Restart OpenCode. |
| Skill missing | Look for `.opencode/skills/structural-search/SKILL.md`. [Update the whole skill](install.md#updating-the-skill) if versions differ. |
| `projectMismatch` | OpenCode and the server disagree on the project. Set the root to the editor project, including when you work in a subdirectory. Restart the client. |
| Empty or partial results | Check the [scope and exclusions](tools.md#workspace-files) and ask for a narrower search. |
| Permission denied | Check the client permissions and the server root. A skill cannot grant access. |

For several projects under one parent, set the root to that parent and
append `"--workspace-mode", "multi-project"` to the server command array.
Select a specific project below it before searching. [Project selection](tools.md#search-a-project)

# OpenCode v2 integration

TreeMCP runs as a native stdio server or a standalone CLI. The
[structural-search skill](../../integrations/opencode-v2/.opencode/skills/structural-search)
explains both interfaces. OpenCode is the client used for the examples.
Other clients can use the same [MCP calls and commands](tools.md#plan-a-search).

TreeMCP 1.1.0 and the bundled skill passed all 22 integration checks on
Windows with [OpenCode 2.7.0](https://github.com/anomalyco/opencode/releases/tag/v2.7.0),
the latest stable release on 2026-12-30. The checks covered direct MCP
tools and the CLI through Git Bash in standalone sessions.

## Install in a project

1. [Install TreeMCP](install.md). Copy the complete `structural-search` directory including `references` into the project's `.opencode/skills/` directory, or use the [installer menu](install.md#optional-opencode-skill).
2. Set `TREEMCP_EXECUTABLE` to the absolute executable path and `TREEMCP_PROJECT_ROOT` to the absolute root of the project to serve. Use forward slashes on Windows. Set the root before moving to a subdirectory.
3. For MCP, copy the [configuration](../../integrations/opencode-v2/opencode.json) into the project root or merge its `mcp.servers.treemcp` entry into the project configuration. Keep `codemode` disabled for direct tools. The client starts TreeMCP itself.
4. For CLI-only use, skip the server entry. Make the executable path, intended editor root and shell permissions available to the agent. A session that cannot run shell commands cannot use the CLI.

The same files ship under `share/doc/treemcp/integrations/opencode-v2`.
For a manual installation, compare `version` in [SKILL.md](../../integrations/opencode-v2/.opencode/skills/structural-search/SKILL.md)
with `treemcp --version`. [Update or repair the skill](install.md#updating-the-skill).
From the project root, with TreeMCP on PATH, use one of these examples.

```sh
export TREEMCP_EXECUTABLE="$(command -v treemcp)"
export TREEMCP_PROJECT_ROOT="$PWD"
```

```powershell
$env:TREEMCP_EXECUTABLE = (Get-Command treemcp.exe).Source.Replace('\', '/')
$env:TREEMCP_PROJECT_ROOT = $PWD.Path.Replace('\', '/')
```

Run a session with a tool-capable model.

```sh
opencode run --standalone --format json "Use the structural-search skill. List Python functions and classes under src. Keep the default search limits."
```

Expect one `treemcp_symbol_search` with the absolute editor root, operation
`definitions`, language `python` and scope `src`. Omitting `kinds` requests
both groups. To limit matches per kind, use `maxMatches`. The `definitions`
operation rejects `maxEntries`. The tool verifies the project before reading
files. Rows start at zero.
If the server advertises a single kind per search (`--max-batch-queries 1`),
request `class` and `function` separately with the same scope and filters.

The skill keeps the operation and batching rules in `SKILL.md`. Open the
[paired MCP and CLI requests](../../integrations/opencode-v2/.opencode/skills/structural-search/references/requests.md)
for exact arguments, the [CLI guide](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md)
for shell quoting or the [worked examples](../../integrations/opencode-v2/.opencode/skills/structural-search/references/workflows.md)
for interpreting results. Routine searches need only the main file.

## Group related requests

Ask for the evidence you need and name the files or directories to include.
The skill groups compatible lookups before calling TreeMCP.

| Request | Expected search |
| --- | --- |
| Compare the APIs of two files | One `outline` with two items |
| Quote two known implementations | One `source` with two selectors, even in one file |
| Quote a function and the helper identified by its body | Two successive `source` calls |
| Count lines across a specific list of files in one language | One `metrics` with a scope list and `totalsOnly` |
| Review the combined impact of several edits in one language | One `callers` with `impact` and `changes` |
| Give all syntax roles and the confirmed callers of a name | One `references` and one `callers` |
| Apply a Tree-sitter pattern to several files | One `structural_search` with `paths` |
| Apply several supplied patterns to the same files | One `batch_search` with shared `paths` and separate `queries` |

For the custom file searches, MCP first needs a [workspace ID](tools.md#search-a-project).
CLI clients need permission for `call` as well as `search` to use custom tools.
Keep the successful entries if one item fails and report which result is missing.

## Select a project

Use the root of the editor project that owns the task, even when the
terminal starts in a subdirectory. If several projects could match, select
one before searching. The server configuration and the root requested by
a search are independent.

- A `project` server accepts its configured root. To share one directory of projects, append `"--workspace-mode", "multi-project"` to the command and configure its root as the parent directory. Only permitted descendants can be selected.
- For another project, a `projectMismatch` result contains no search evidence. With permission, the agent can run the [CLI](../../integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md) for the requested root. The server continues serving its original project.
- An explicit CLI request goes directly to the shell even with MCP connected. Configure a usable shell in the client and allow the intended command. The tested shell examples use Bash, including Git Bash on Windows. Carry over [directory exclusions](tools.md#directory-exclusions) and resource limits.
- Stop on denied access, malformed results, tool failures or query errors. A partial or empty result is also no reason to switch interfaces.

For a Python inventory with classes and functions under default limits, expect one
`search definitions --language python --scope src` command without
`--kind` when requesting CLI. The two groups come from `evidence.items`
in the same result. With a single-kind limit, repeat `--max-batch-queries 1`
before `search` in both commands. Run the `--kind class` search first and
wait for its result before running `--kind function`. Stop on any error or denial.

For enforceable access restrictions configure permissions in the
client and restrict the server root. A skill alone cannot enforce either.
If a task requires CLI-only access, also restrict the client's independent
file reader and MCP tools for that session. Removing the shell alone can
still leave source files readable through the client.

For custom Tree-sitter queries and syntax trees see [project selection](tools.md#search-a-project).

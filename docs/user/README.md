# TreeMCP user guide

[Install or update](install.md) · [Tool reference](tools.md) · [OpenCode setup](opencode.md)

This guide covers **TreeMCP 1.1.0**. Run `treemcp --version` first.
The first inline search below also works on 1.0.0. For that release use
the [1.0.0 documentation](https://github.com/sigdev2/treemcp/blob/v1.0.0/docs/README.md).
For `treemcp search` and the current skill, [install 1.1.0 or build it locally](install.md).

## First search from the terminal

After installing TreeMCP, try this search in Bash or PowerShell. It searches
the included string, so it also works in an empty directory.

```sh
echo '{"language":"python","source":"def answer(): pass","query":"(function_definition name: (identifier) @name)"}' | treemcp call structural_search --args -
```

Look for `answer` in the capture named `name`. The query selects a function
definition and captures just its name. Its byte range starts at 4 and ends
before 10. To search your own project, replace `"source":"def answer(): pass"`
with `"paths":["."]` and run the command from the project root.

To include `docs` in a scoped search while keeping the other default exclusions,
run this from the project root.

```sh
echo '{"language":"python","query":"(identifier) @name","paths":["docs"]}' | treemcp --remove-ignore-dir docs call structural_search --args -
```

[Directory exclusions and startup options](tools.md#directory-exclusions)

### CLI input and output

For a first look at a project, run `treemcp search repository_map --scope .`.
To find [direct importers](tools.md#trace-module-dependencies) run
`treemcp search dependencies --scope src --file src/api.py --direction reverse`.

For [names, signatures and calls](tools.md#plan-a-search), use a direct command.
For example, `treemcp search definitions --language python --scope src`
finds classes and functions. Run `treemcp search outline --file src/api.py`
for one file's API. Add `--missing-docs` to list undocumented declarations.
Use `treemcp search references --file src/api.py --name answer` for every
syntax occurrence of that name. For the implementation of a known function use
`treemcp search source --file src/api.py --target answer`.
Supply `--workspace-root DIR` before `search` to
select a different project. The CLI runs independently of any MCP server.

For JSON use `treemcp [--workspace-root DIR] call TOOL [--args JSON|-]`. The current
directory is the default root. Use `--args -` to read one UTF-8 JSON object
from stdin (up to 1 MiB). Omitting `--args` passes an empty object, as in
`treemcp call languages`.

For non-ASCII input in Windows PowerShell, set both pipe and console encodings
before running the command.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
```

| Exit | What to check |
| --- | --- |
| 0 | Read the JSON line on stdout. Inspect `status` for planned searches, `valid` for query validation and the completion flags for searches. |
| 1 | Read stderr for a tool or I/O failure. |
| 2 | Check command syntax, argument JSON and the workspace path. |

## Connect an MCP client

1. In your client's MCP settings, add a **local stdio server**. Set the executable to the absolute path of the installed `treemcp` or `treemcp.exe`. [Executable paths](install.md#paths-and-updates)
2. Supply two arguments, `--workspace-root` and the absolute path to your project. Pass a path containing spaces as one argument.
3. Connect the client. Ask “Use TreeMCP to find the Python function definitions in `src` and show their file locations.”

Clients using MCP revision `2025-11-25` can discover the tools with
`tools/list`. Call `symbol_search` with the editor's absolute `projectRoot`
and search arguments. For custom queries on files use `check_workspace`
and the [returned workspace ID](tools.md#search-a-project). OpenCode users can copy the
supplied project configuration and skill. [OpenCode instructions](opencode.md)

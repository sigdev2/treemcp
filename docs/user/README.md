# Search your project with TreeMCP

[Install or update](install.md) · [OpenCode setup](opencode.md) · [Command reference](tools.md)

Run `treemcp --version`. These examples use **1.1.0**. If you downloaded 1.0.0,
see the [1.0.0 guide](https://github.com/sigdev2/treemcp/blob/v1.0.0/README.md).

## First search from the terminal

Open Bash or PowerShell in your project root. Start with an overview.

```sh
treemcp search repository_map --scope .
```

Look under `evidence.inventory` for languages, directories and possible
entry points. To explore a file, replace `src/worker.py` with a path from
your project. Use forward slashes on both platforms.

```sh
treemcp search outline --file src/worker.py
```

The outline lists names and signatures. Pick a name and try the next step.

| I want to… | Example |
| --- | --- |
| [Find a definition](tools.md#find-definitions-by-name) | `treemcp search definitions --language python --scope src --name refresh` |
| [Read a method](tools.md#read-a-declaration) | `treemcp search source --file src/worker.py --target Worker.refresh` |
| [Find callers](tools.md#trace-callers-and-callees) | `treemcp search callers --file src/worker.py --target Worker.refresh --scope .` |
| [Find related tests](tools.md#find-related-tests) | `treemcp search tests --file src/worker.py --target Worker.refresh --scope .` |

## Read the answer

- Check `status` first. `complete` means the search finished. For `partial` or `clipped`, [check what is missing](tools.md#plan-a-search) or narrow the scope.
- Row 0 is line 1 in most editors. Columns count UTF-8 bytes. After editing a file, search again to refresh locations.
- Missing a file? Check [ignored directories](tools.md#directory-exclusions), filename case and [language support](tools.md#grammar-selection). From a subdirectory put `--workspace-root <project-directory>` before `search`.

## Connect an MCP client

1. Add a local **stdio** server. Use the [absolute executable path](install.md#paths-and-updates).
2. Pass `--workspace-root` and the absolute project directory as two arguments. Keep paths with spaces together. The client starts TreeMCP.
3. Ask “Use TreeMCP to list Python functions in src with their file locations.”

Use [OpenCode setup](opencode.md) for a ready-made example. Give the client
access only to projects you want it to read. Check how it stores conversations
and sends snippets to the model.

## Use JSON in a script

`treemcp call TOOL --args -` reads a UTF-8 JSON object from standard input.
Try this example in any directory. Look for `answer` in the captures.

```sh
echo '{"language":"python","source":"def answer(): pass","query":"(function_definition name: (identifier) @name)"}' | treemcp call structural_search --args -
```

Exit code 0 means a response is available. Check the [result flags](tools.md#read-a-search-result).
For code 1 read the error on stderr. For code 2 check the command, JSON and path.
For non-ASCII input in Windows PowerShell, set both encodings first.

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
```

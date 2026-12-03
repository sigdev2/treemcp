# Getting started

| Task | Prerequisites |
| --- | --- |
| Run a release archive | Windows x64 or Linux x86-64 with a compatible loader and glibc (2.35 or newer for v1.0.0). The archive bundles Qt and the compiler runtime libraries. [Install a release](../../README.md#install). |
| Build from a source checkout | C11 and C++20 compilers, CMake 3.22+ and Qt Core development files 6.4.1+. The Windows presets use MinGW Make and the compiler matching the Qt kit. Linux and WSL use GCC and Ninja. |
| Run the full Debug or Release CTest suite | Install Python 3 before configuring the preset. CMake omits the Python-driven suites when it cannot find the interpreter. Use `ctest --preset <preset> -N` to list registered tests and compare with the [CI inventory](../development/testing.md#continuous-integration). |
| Build an audited release archive | Use a bundled Release build, Python 3.10+ and the [reference kits and runtime providers](../development/dependencies.md#reference-package-audit). See [packaging](deployment.md#archives). |

The checkout includes Tree-sitter and all nine grammars. Compilation works
offline without Python, Node.js or the Tree-sitter CLI.

- [Windows with MinGW](windows.md)
- [Linux and WSL](linux.md)
- [Local configuration](configuration.md)
- [Installation and deployment](deployment.md)

The binary is named `treemcp`. Use `--help` for usage and
`--version` for the build version. The `--self-check` option parses an in-memory fixture for each language,
executes a query, checks capture boundaries and verifies invalid-query rejection.
It runs through a Qt Core event loop and never accesses project source files.

## One-shot tool calls

```text
treemcp [--workspace-root DIR] call TOOL [--args JSON|-]
```

Use any of the five tool names with the same argument object as in MCP.
The current directory is the default workspace root. Use `--args -` to
read one UTF-8 JSON object to EOF from stdin, or supply the object inline.
The CLI accepts up to 1 MiB of argument JSON. When `--args` is omitted,
the tool receives an empty object.

```powershell
treemcp call languages
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
'{"language":"python","source":"def café(): pass","query":"(function_definition name: (identifier) @name)"}' |
    treemcp --workspace-root . call structural_search --args -
```

`$OutputEncoding` sends UTF-8 without a BOM to the native command, including
in Windows PowerShell 5.1. The console encoding lets PowerShell read the UTF-8
reply. The captured name is `café`.

Exit 0 returns a single UTF-8 JSON line with the tool result. Check
`valid` for query validation and inspect diagnostics and completion
flags for partial search results. Exit 1 reports a tool or I/O failure
and exit 2 reports invalid invocation, input or workspace configuration.
Diagnostics go to stderr. [Tool arguments and limits](../reference/tools.md)

## MCP stdio

Start the executable without a subcommand as a stdio child process. Send each of
the following lines to stdin, waiting for the initialize response before
sending the notification. Read responses from stdout and close stdin to exit.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"example","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"languages","arguments":{}}}
```

CLI diagnostics use stderr. Exit status is 0 for a successful self-check or
normal EOF, 1 for a failed self-check or transport error and 2 for invalid invocation.

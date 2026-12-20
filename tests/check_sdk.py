"""Optional compatibility check using the official MCP Python SDK. Pass the server executable."""

import asyncio
from importlib.metadata import version
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


if not __debug__:
    raise RuntimeError("The SDK check requires Python assertions.")


async def check(executable: Path, workspace: Path, mode: str) -> None:
    root = workspace if mode == "project" else workspace.parent
    server = StdioServerParameters(command=str(executable.resolve()),
                                  args=["--workspace-root", str(root), "--workspace-mode", mode])
    async with stdio_client(server) as streams:
        async with ClientSession(*streams) as client:
            handshake = await client.initialize()
            assert handshake.protocolVersion == "2025-11-25"
            await client.send_ping()
            catalog = await client.list_tools()
            query = '((function_definition name: (identifier) @name) (#eq? @name "answer"))'
            source = "def answer():\n    return 42\n"
            examples = {
                "languages": [{}],
                "query_validate": [
                    {"language": "python", "query": query},
                    {"language": "python", "query": query, "explain": True},
                    {"language": "python", "query": "(unknown_node)", "explain": True},
                    {"language": "python", "query": "(unknown_node)"},
                ],
                "syntax_tree": [{"language": "python", "source": source}, {"language": "python", "path": "example.py"}],
                "symbol_search": [{"operation": "definitions", "language": "python", "scope": ".", "kinds": "function"},
                                  {"operation": "definitions", "language": "python", "scope": ["."],
                                   "kinds": ["class", "function"]},
                                  {"operation": "node_at", "file": "example.py", "language": "python",
                                   "row": 0, "column": 4, "maxTextBytes": 16, "maxChildren": 8},
                                  {"operation": "definitions", "file": "example.py", "details": True,
                                   "name": "answer", "kinds": ["function", "method", "variable", "import"]},
                                  {"operation": "metrics", "file": "example.py", "details": True},
                                  {"operation": "metrics", "scope": ".", "language": "python", "breakdown": True, "minLines": 1},
                                  {"operation": "repository_map", "scope": "."},
                                  {"operation": "dependencies", "file": "example.py", "scope": "."},
                                  {"operation": "references", "file": "example.py", "name": "answer"},
                                  {"operation": "outline", "file": "example.py", "missingDocs": True},
                                  {"operation": "definitions", "file": "example.py", "prefix": "ans", "documentation": True},
                                  {"operation": "outline", "file": "example.py"},
                                  {"operation": "source", "file": "example.py", "target": "answer", "kind": "function"},
                                  {"operation": "source", "items": [{"id": "a", "file": "example.py", "target": "answer"},
                                                                      {"id": "b", "file": "example.py", "target": "answer",
                                                                       "startByte": 0}]},
                                  {"operation": "outline", "items": [{"id": "a", "file": "example.py"},
                                                                       {"id": "b", "file": "example.h", "language": "cpp"}],
                                   "explicitRanges": True},
                                  {"operation": "definitions", "file": "example.py", "explicitRanges": True},
                                  {"operation": "node_at", "file": "example.py", "startByte": 4},
                                  {"operation": "metrics", "scope": ".", "language": "python", "totalsOnly": True},
                                  {"operation": "outline", "language": "cpp", "file": "example.h"},
                                  {"operation": "callers", "target": "answer", "file": "example.py", "scope": ["."]},
                                  {"operation": "tests", "target": "answer", "file": "example.py", "scope": "."},
                                  {"operation": "callers", "impact": True, "scope": ".",
                                   "changes": [{"file": "example.py", "target": "answer"},
                                               {"file": "example.py", "startByte": 0, "endByte": 3}]},
                                  {"operation": "callees", "target": "answer", "file": "example.py", "scope": ["."]}],
                "structural_search": [
                    {"language": "python", "source": source, "query": query},
                    {"language": "python", "path": "example.py", "query": query},
                    {"language": "python", "paths": ["."], "include": ["*.py"], "query": query},
                ],
                "batch_search": [{"paths": ["."], "queries": [
                    {"id": "functions", "language": "python", "query": query},
                    {"id": "invalid", "language": "python", "query": "(unknown_node)"},
                ]}],
                "check_workspace": [{"projectRoot": str(workspace)}, {"projectRoot": str(root.parent)}],
                "release_workspace": [{}],
            }
            assert [tool.name for tool in catalog.tools] == list(examples)
            selected = await client.call_tool("check_workspace", {"projectRoot": str(workspace)})
            identifier = selected.structuredContent["workspaceId"]
            for tool in catalog.tools:
                session_tool = tool.name in ("check_workspace", "release_workspace")
                hint = tool.annotations.readOnlyHint if tool.annotations else None
                assert (hint is True) == (not session_tool), tool.name
                Draft202012Validator.check_schema(tool.inputSchema)
                Draft202012Validator.check_schema(tool.outputSchema)
                inputs = Draft202012Validator(tool.inputSchema)
                outputs = Draft202012Validator(tool.outputSchema)
                if tool.name == "query_validate":
                    # JSON Schema counts code points. TreeMCP also limits UTF-8 bytes.
                    limit = tool.inputSchema["properties"]["query"]["x-maxUtf8Bytes"]
                    for extra in ("", "x"):
                        args = {"language": "python", "query": "\u03c0" * (limit // 2) + extra}
                        inputs.validate(args)
                        assert bool((await client.call_tool(tool.name, args)).isError) == bool(extra)
                for original in examples[tool.name]:
                    args = dict(original)
                    file_call = "path" in args or "paths" in args
                    if tool.name == "symbol_search":
                        assert not inputs.is_valid(args)
                        args["projectRoot"] = str(workspace)
                    if file_call or tool.name == "release_workspace":
                        args["workspaceId"] = identifier
                    inputs.validate(args)
                    result = await client.call_tool(tool.name, args)
                    assert not result.isError
                    outputs.validate(result.structuredContent)
                    assert json.loads(result.content[0].text) == result.structuredContent
                    if tool.name == "symbol_search":
                        # The sole function returns a literal and has no callers.
                        empty = args["operation"] in ("callers", "callees", "tests", "dependencies")
                        assert result.structuredContent["status"] == ("empty" if empty else "complete"), args
                        assert result.structuredContent["absenceSupported"] == empty
                        other = dict(args, projectRoot=str(root.parent))
                        mismatch = await client.call_tool(tool.name, other)
                        outputs.validate(mismatch.structuredContent)
                        assert mismatch.structuredContent["status"] == "projectMismatch"
                    if tool.name == "structural_search":
                        capture, = result.structuredContent["matches"][0]["captures"]
                        assert capture["name"] == "name" and capture["text"] == "answer"
                        assert (capture["range"]["startByte"], capture["range"]["endByte"]) == (4, 10)
                    if file_call:
                        del args["workspaceId"]
                        assert inputs.is_valid(args) == (mode == "project"), (tool.name, args)
                        assert bool((await client.call_tool(tool.name, args)).isError) == (mode == "multi-project")
                        for invalid in ("", None, 123, "x" * 65):
                            bad = dict(args, workspaceId=invalid)
                            assert not inputs.is_valid(bad) and (await client.call_tool(tool.name, bad)).isError
                        unknown = dict(args, workspaceId="x" * 64)
                        inputs.validate(unknown)
                        failure = await client.call_tool(tool.name, unknown)
                        assert failure.isError and failure.meta["treemcp/errorCode"] == "invalid_workspace_id"
                    elif tool.name == "release_workspace":
                        assert result.structuredContent == {"released": True}
                        failure = await client.call_tool(tool.name, args)
                        assert failure.isError and failure.meta["treemcp/errorCode"] == "invalid_workspace_id"
                        for invalid in ({}, {"workspaceId": ""}, {"workspaceId": 1}, {"workspaceId": "x" * 65}):
                            assert not inputs.is_valid(invalid) and (await client.call_tool(tool.name, invalid)).isError
                    elif tool.name == "symbol_search":
                        bad = dict(args, workspaceId=identifier)
                        assert not inputs.is_valid(bad)
                        failure = await client.call_tool(tool.name, bad)
                        assert failure.structuredContent["status"] == "invalid"
                    elif tool.name != "check_workspace":
                        bad = dict(args, workspaceId=identifier)
                        assert not inputs.is_valid(bad) and (await client.call_tool(tool.name, bad)).isError
                    else:
                        expected = {"matches": True, "workspaceId": identifier} if args == examples[tool.name][0] else {
                            "matches": False}
                        assert result.structuredContent == expected, result
                        assert not outputs.is_valid({"matches": False, "workspaceId": identifier})
                        assert not outputs.is_valid({"matches": True})
                if tool.name == "symbol_search":
                    for file, kind, source in [
                        ("box.swift", "extension", "extension Box { func run() {} }"),
                        ("test.zig", "test", 'test "works" {}'),
                        ("handle.zig", "opaque", "const Handle = opaque {};"),
                    ]:
                        (workspace / file).write_text(source + "\n", encoding="utf-8")
                        for selection in [dict(file=file), dict(items=[dict(id="one", file=file)])]:
                            args = dict(operation="outline", projectRoot=str(workspace), **selection)
                            inputs.validate(args)
                            data = (await client.call_tool(tool.name, args)).structuredContent
                            outputs.validate(data)
                            evidence = data["evidence"]
                            row = evidence["results"][0] if "items" in selection else evidence
                            assert row["entries"][0]["kind"] == kind, data
                        (workspace / file).unlink()
                    args = dict(operation="source", projectRoot=str(workspace), maxTextBytes=4, items=[
                        dict(id="ok", file="example.py", target="answer"),
                        dict(id="stale", file="example.py", target="answer", startByte=4),
                        dict(id="missing", file="missing.py", target="answer")])
                    inputs.validate(args)
                    data = (await client.call_tool(tool.name, args)).structuredContent
                    outputs.validate(data)
                    assert data["status"] == "partial" and data["clipped"]
                    assert [r["status"] for r in data["evidence"]["results"]] == ["clipped", "stale", "failed"]
                    args = dict(operation="tests", file="spec.js", target="answer", scope="spec.js",
                                projectRoot=str(workspace))
                    inputs.validate(args)
                    paths = (await client.call_tool(tool.name, args)).structuredContent
                    outputs.validate(paths)
                    assert paths["evidence"]["tests"] == [
                        dict(reason="helper", node=2, edgePath=[1, 0], hops=2, detection="callback")]
                    args = dict(operation="callers", impact=True, scope="spec.js", projectRoot=str(workspace),
                                changes=[dict(file="spec.js", target="answer"),
                                         dict(file="spec.js", startByte=0, endByte=1, deleted=True)])
                    inputs.validate(args)
                    review = (await client.call_tool(tool.name, args)).structuredContent
                    outputs.validate(review)
                    assert review["status"] == "partial" and not review["absenceSupported"]
                    assert review["evidence"]["changes"] == [dict(status="mapped", node=0), dict(status="deleted")]
                if tool.name == "batch_search":
                    batch = examples[tool.name][0]
                    bad = dict(batch, workspaceId=identifier, queries=[dict(batch["queries"][0], workspaceId=identifier)])
                    assert not inputs.is_valid(bad) and (await client.call_tool(tool.name, bad)).isError
                invalid = {**examples[tool.name][0], "extra": True}
                if tool.name == "symbol_search":
                    invalid["projectRoot"] = str(workspace)
                assert not inputs.is_valid(invalid)
                failed = await client.call_tool(tool.name, invalid)
                if tool.name == "symbol_search":
                    assert failed.structuredContent["status"] == "invalid"
                else:
                    assert failed.isError


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        workspace = Path(directory) / "project"
        workspace.mkdir()
        (workspace / "example.py").write_text("def answer():\n    return 42\n", encoding="utf-8")
        (workspace / "example.h").write_text("struct Box { int get() const; };\n", encoding="utf-8")
        (workspace / "spec.js").write_text('function answer() {}\nfunction helper() { answer(); }\n'
                                           'test("via", () => helper());\n', encoding="utf-8")
        for mode in ("project", "multi-project"):
            asyncio.run(check(Path(sys.argv[1]), workspace, mode))
    print(f"MCP Python SDK {version('mcp')}: discovery and schemas for all tools in both workspace modes passed")

"""Exercise startup policy through live MCP and CLI, including recovery after dense input."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_batch import params, query
from check_concurrency import cancel, search
from check_workspace import checked_project, wire_session, write

MIB = 1024**2


def source(size):
    prefix = b"def target(): pass\n#"
    return prefix + b"x" * (size - len(prefix))


def check(program, root):
    root.mkdir()
    option = "--max-file-size"
    for invalid in ("0", "-1", "+8388608", "8388607", "33554433", "32MiB", " 8388608", "8.5",
                    "18446744073709551616", "0x1000000", "8_388_608"):
        for mode in ([], ["call", "languages"]):
            result = subprocess.run([program, option, invalid, *mode], input=b"", capture_output=True, timeout=5)
            assert result.returncode == 2 and not result.stdout and option.encode() in result.stderr, result
    for flags in ([option], [option, "8388608", option, "8388608"]):
        assert subprocess.run([program, *flags], input=b"", capture_output=True, timeout=5).returncode == 2

    def plan(operation="outline", **args):
        return dict(name="symbol_search", arguments=dict(projectRoot=str(root), operation=operation,
                                                         file="large.py", **args))

    for limit in (8*MIB, 8*MIB+17, 16*MIB, 32*MIB):
        flags = [] if limit == 8*MIB else [option, str(limit)]
        with wire_session(program, root, *flags) as (_, _, request):
            tools = request("tools/list", {})["tools"]
            descriptor = next(tool for tool in tools if tool["name"] == "symbol_search")
            fields = descriptor["outputSchema"]["properties"]["plan"]["properties"]
            for key in ("startByte", "row", "column"):
                assert fields[key]["maximum"] == descriptor["inputSchema"]["properties"][key]["maximum"] == limit
            invalid = plan("callers", scope="large.py", target="target", startByte=limit+1, dryRun=True)
            assert request("tools/call", invalid)["structuredContent"]["status"] == "invalid"
            for size in (limit-1, limit, limit+1):
                write(root, "large.py", source(size))
                data = request("tools/call", plan())["structuredContent"]
                result = subprocess.run([program, "--workspace-root", root, *flags, "search", "outline",
                                         "--file", "large.py"], capture_output=True, check=True, timeout=30)
                assert data == json.loads(result.stdout)
                if size > limit:
                    assert data["status"] == "failed" and "byte limit" in data["message"], data
                    assert not data["absenceSupported"]
                else:
                    assert data["status"] == "complete" and data["evidence"]["entries"][0]["name"] == "target"
            batch = params([query("q")], paths=["large.py"])
            result = request("tools/call", batch)["structuredContent"]
            assert result["incomplete"] and result["stats"]["filesRead"] == 0
            assert "byte limit" in result["diagnostics"][0]["message"]
            assert request("tools/call", search(path="large.py"))["isError"]
            write(root, "large.py", "again\n")
            assert request("tools/call", search(path="large.py"))["structuredContent"]["matches"]

    write(root, "large.py", source(8*MIB+1))
    with wire_session(program, root.parent, "--workspace-mode", "multi-project", option, str(16*MIB)) as (_, _, request):
        workspace = checked_project(request, root)
        for call in (search(path="large.py"), search(paths=["large.py"]),
                     params([query("q")], paths=["large.py"]),
                     dict(name="syntax_tree", arguments=dict(language="python", path="large.py"))):
            call["arguments"]["workspaceId"] = workspace
            data = request("tools/call", call)["structuredContent"]
            assert not data["truncated"], data
            if call["name"] == "syntax_tree":
                module = data["nodes"][0]
                assert module["type"] == "module" and module["range"]["endByte"] == 8*MIB+1
                assert not data["hasSyntaxErrors"]
                continue
            assert not data["incomplete"]
            if call["name"] == "batch_search":
                assert data["stats"]["treeBuilds"] == 1
                data, = data["items"]
                assert data["id"] == "q" and not data["incomplete"] and not data["truncated"]
            match, = data["matches"]
            capture, = match["captures"]
            assert match["path"] == "large.py" and not data["hasSyntaxErrors"]
            assert capture["text"] == "target" and capture["range"]["startByte"] == 4
        definitions = request("tools/call", plan("definitions", kinds="function"))["structuredContent"]
        assert definitions["status"] == "complete"
        hit, = definitions["evidence"]["items"][0]["matches"]
        assert hit["name"] == "target" and hit["range"]["startByte"] == 4
        graph = plan("callers", target="target", scope="large.py")
        assert request("tools/call", graph)["structuredContent"]["status"] == "empty"

    with wire_session(program, root, option, str(32*MIB), "--workers", "2") as (send, receive, request):
        for invalid in (search(source="x", maxFileSize=1), search(source="x"*(512*1024+1)),
                        search(source="x", query="x"*65537)):
            assert request("tools/call", invalid)["isError"]
        assert request("tools/call", plan(maxFileSize=1))["structuredContent"]["status"] == "invalid"
        ignore = write(root, ".gitignore", "#" + "x"*65536)
        result = request("tools/call", plan())["structuredContent"]
        assert result["status"] == "failed" and ".gitignore" in result["message"], result
        ignore.unlink()
        prefix = b"#" + b"x"*(8*MIB) + b"\n"
        write(root, "large.py", prefix + b"def target(): pass\ndef caller(): target()\n")
        outline = request("tools/call", plan())["structuredContent"]
        offset = outline["evidence"]["entries"][0]["range"]["startByte"]
        assert offset == len(prefix)
        deps = request("tools/call", plan("dependencies", scope="large.py"))["structuredContent"]
        assert deps["status"] == "empty" and deps["scanned"]["treeBuilds"] == 1
        inventory = request("tools/call", dict(name="symbol_search", arguments=dict(
            projectRoot=str(root), operation="repository_map", scope="large.py")))["structuredContent"]
        assert inventory["evidence"]["inventory"]["declarations"] == 2
        refs = request("tools/call", plan("references", name="target"))["structuredContent"]
        sites = refs["evidence"]["references"]
        assert [r["role"] for r in sites] == ["definition", "call"]
        assert sites[0]["range"]["startByte"] == offset+4
        one = plan("source", target="target", startByte=offset)
        selected = request("tools/call", one)["structuredContent"]
        assert selected["evidence"]["source"]["text"] == "def target(): pass"
        items = [dict(id="late", file="large.py", target="target", startByte=offset)]
        many = dict(operation="source", projectRoot=str(root), items=items)
        group = request("tools/call", dict(name="symbol_search", arguments=many))["structuredContent"]
        assert group["evidence"]["results"][0]["source"] == selected["evidence"]["source"]
        position = plan("node_at", language="python", startByte=offset+4, maxTextBytes=6)
        node = request("tools/call", position)["structuredContent"]
        assert node["status"] == "complete" and node["evidence"]["node"]["text"] == "target"
        graph = plan("callers", target="target", scope="large.py", startByte=offset)
        result = request("tools/call", graph)["structuredContent"]
        cli = subprocess.run([program, "--workspace-root", root, option, str(32*MIB), "search", "callers",
                              "--file", "large.py", "--scope", "large.py", "--target", "target",
                              "--start-byte", str(offset)], capture_output=True, check=True, timeout=30)
        assert result == json.loads(cli.stdout) and result["status"] == "complete"
        assert result["evidence"]["nodes"][1]["qualifiedName"] == "caller"
        impact = dict(graph["arguments"], impact=True, changes=[
            dict(file="large.py", startByte=offset, endByte=offset+3)])
        for key in ("file", "target", "startByte"):
            del impact[key]
        review = request("tools/call", dict(name="symbol_search", arguments=impact))["structuredContent"]
        assert review["evidence"]["impact"][1]["edgePath"] == [0], review
        write(root, "large.py", b"a=b\n" * (8*MIB))
        write(root, "root.py", "def run(): pass\n")
        trace = dict(operation="callees", file="root.py", target="run", scope="large.py", projectRoot=str(root))
        graph = request("tools/call", dict(name="symbol_search", arguments=trace))["structuredContent"]
        assert graph["status"] == "partial" and graph["scanned"]["filesRead"] == 2
        assert graph["scanned"]["treeBuilds"] == 1 and graph["scanned"]["files"] == ["root.py"]
        deps = request("tools/call", plan("dependencies", scope="root.py"))["structuredContent"]
        assert deps["status"] == "partial" and deps["scanned"]["treeBuilds"] == 0
        assert not deps["evidence"] and not deps["absenceSupported"]
        active = [send("tools/call", plan()) for _ in range(2)]
        assert request("ping", {}) == {}
        for ident in active:
            cancel(send, ident)
        ids = {send("tools/call", plan()), send("tools/call", search(path="large.py"))}
        for _ in range(2):
            reply, _ = receive()
            ids.remove(reply["id"])
            assert "parser allocation budget" in reply["result"]["content"][0]["text"], reply
        assert request("tools/call", search(source="ok"))["structuredContent"]["matches"]
        data = request("tools/call", params([query("q")], paths=["large.py"]))["structuredContent"]
        assert data["incomplete"] and data["items"][0]["incomplete"] and not data["stats"]["treeBuilds"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp, "project"))

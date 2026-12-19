"""Run all MCP tools with a read-only workspace and working directory."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import captures, check_invalid_workspace, wire_session
from check_symbols import FIXTURES


def drop_write_override():
    # Root in a build container can bypass mode bits. Drop just CAP_DAC_OVERRIDE
    # for the fixture and its descendants before creating any files.
    if sys.platform == "linux" and os.geteuid() == 0:
        status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines())
        if int(status["CapEff"], 16) & 2:
            os.execlp("setpriv", "setpriv", "--bounding-set=-dac_override", "--",
                      sys.executable, "-B", *sys.argv)


@contextmanager
def read_only(cwd, root, source):
    if os.name == "nt":
        # A Windows directory's read-only attribute does not prevent file creation.
        def acl(*args):
            subprocess.run(["icacls", str(cwd), *args, "/T", "/Q"], check=True,
                           stdout=subprocess.DEVNULL)
        try:
            acl("/deny", "*S-1-1-0:(WD,AD,WEA,WA,DC,DE)")
            yield
        finally:
            acl("/remove:d", "*S-1-1-0")
    else:
        try:
            source.chmod(0o444)
            root.chmod(0o555)
            cwd.chmod(0o555)
            yield
        finally:
            cwd.chmod(0o700)
            root.chmod(0o700)
            source.chmod(0o600)


def exercise(program, prefix=()):
    sizes = []
    with tempfile.TemporaryDirectory() as temp:
        cwd = Path(temp)
        root = cwd / "workspace"
        root.mkdir()
        outside = cwd / "project-probe-existing"
        outside.mkdir()
        source = root / "acceptance_fixture.py"
        contents = b"def expected(): pass\n"
        source.write_bytes(contents)
        with read_only(cwd, root, source):
            for probe, mode in ((cwd / "probe", "xb"), (root / "probe", "xb"), (source, "ab")):
                try:
                    with probe.open(mode):
                        pass
                except PermissionError:
                    continue
                raise AssertionError(f"Fixture allows writing {probe}. Run with ordinary user permissions.")
            with wire_session(program, root, "--workers", "2", prefix=prefix, reply_sizes=sizes) as (_, _, request):
                def call(tool_name, **arguments):
                    reply = request("tools/call", {"name": tool_name, "arguments": arguments})
                    assert not reply.get("isError"), reply
                    return reply["structuredContent"]

                tools = request("tools/list", {})["tools"]
                read_only_tools = {"languages", "query_validate", "syntax_tree", "symbol_search",
                                   "structural_search", "batch_search"}
                assert {tool["name"] for tool in tools} == read_only_tools | {"check_workspace", "release_workspace"}
                for tool in tools:
                    hint = tool.get("annotations", {}).get("readOnlyHint", False)
                    assert hint is (tool["name"] in read_only_tools), tool["name"]

                languages = call("languages")["languages"]
                assert set(FIXTURES) == {entry["id"] for entry in languages}
                for language, (_, example, *_) in FIXTURES.items():
                    tree = call("syntax_tree", language=language, source=example, maxDepth=2)
                    assert tree["nodes"] and not tree["hasSyntaxErrors"], (language, tree)
                query = dict(language="python", query="(identifier) @name")
                assert call("query_validate", **query)["valid"]
                assert call("query_validate", explain=True, **query)["explanation"]["captureCount"] == 1
                match = call("check_workspace", projectRoot=str(root))
                assert match["matches"] is True and match["workspaceId"], match
                for directory in (outside, cwd / "project-probe-absent"):
                    assert call("check_workspace", projectRoot=str(directory)) == {"matches": False}
                selection = dict(workspaceId=match["workspaceId"])
                rejected = request("tools/call", {"name": "syntax_tree", "arguments": {
                    "language": "python", "path": source.name, "workspaceId": "foreign-session"}})
                check_invalid_workspace(rejected)
                selected_file = dict(projectRoot=str(root), file=source.name)
                node = call("symbol_search", operation="node_at", language="python", startByte=4, **selected_file)
                assert node["status"] == "complete", node
                metrics = call("symbol_search", operation="metrics", breakdown=True, minComplexity=1,
                               minNesting=0, minLines=1, **selected_file)
                assert metrics["evidence"]["functions"][0]["qualifiedName"] == "expected"
                survey = call("symbol_search", projectRoot=str(root), operation="repository_map", scope=source.name)
                assert survey["evidence"]["inventory"]["declarations"] == 1
                deps = call("symbol_search", operation="dependencies", scope=source.name, **selected_file)
                assert deps["status"] == "empty" and deps["evidence"]["imports"] == []
                refs = call("symbol_search", operation="references", name="expected", **selected_file)
                assert refs["evidence"]["references"][0]["role"] == "definition"
                outline = call("symbol_search", operation="outline", documentation=True, maxDocBytes=12, **selected_file)
                assert outline["evidence"]["entries"][0]["name"] == "expected" and outline["status"] == "complete"
                selected = call("symbol_search", operation="source", target="expected", kind="function", **selected_file)
                assert selected["evidence"]["source"]["text"] == "def expected(): pass"
                items = [dict(id=str(i), file=source.name, target="expected", startByte=0) for i in range(2)]
                pair = call("symbol_search", operation="source", projectRoot=str(root), items=items, maxTextBytes=3)
                assert [r["source"]["text"] for r in pair["evidence"]["results"]] == ["def", "def"]
                owned = call("symbol_search", operation="definitions", owner="C", prefix="ex", **selected_file)
                assert owned["status"] == "empty"
                planned = call("symbol_search", operation="definitions", qualifiedName="expected", missingDocs=True,
                               **selected_file)
                assert planned["status"] == "complete" and planned["scanned"]["treeBuilds"] == 1
                for operation in ("callers", "callees", "tests"):
                    graph = call("symbol_search", operation=operation, scope=".", target="expected", **selected_file)
                    assert graph["scanned"]["filesRead"] == 1
                    assert graph["evidence"]["edges"] == [] and graph["status"] == "empty"
                impact = call("symbol_search", operation="callers", impact=True, scope=".", projectRoot=str(root),
                              changes=[dict(file=source.name, target="expected"), dict(file=source.name, startByte=0, endByte=1)])
                assert impact["scanned"]["filesRead"] == 1 and impact["evidence"]["affectedFiles"] == [source.name]
                assert impact["evidence"]["changes"] == [dict(status="mapped", node=0)] * 2
                mismatch = call("symbol_search", operation="outline", projectRoot=str(outside), file=source.name)
                assert mismatch["status"] == "projectMismatch" and "scanned" not in mismatch
                tree = call("syntax_tree", language="python", path=source.name, **selection)
                assert tree["nodes"][0]["type"] == "module" and not tree["hasSyntaxErrors"]
                for _ in range(2):
                    # Exercise Qt's regex engine under the process trace.
                    single = call("structural_search", paths=["."], include=["*.py"], **query, **selection)
                    batch = call("batch_search", paths=["."], include=["*.py"],
                                 queries=[dict(query, id="names")], **selection)
                    item, = batch["items"]
                    assert not single["incomplete"] and not batch["incomplete"]
                    assert item["id"] == "names" and item["matches"] == single["matches"]
                    assert captures(single) == [(source.name, "expected")]
                    assert batch["stats"]["filesRead"] == batch["stats"]["treeBuilds"] == 1
                assert call("release_workspace", **selection) == {"released": True}
            assert set(cwd.rglob("*")) == {root, source, outside} and source.read_bytes() == contents
    print(f"{os.name}: creation in cwd and workspace and writing source denied; "
          "all MCP tools passed, including project selection, file calls and release")
    return sizes


if __name__ == "__main__":
    drop_write_override()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    exercise(parser.parse_args().program.resolve())

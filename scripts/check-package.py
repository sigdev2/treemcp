"""Exercise the shipped example and stdio catalog in an extracted reference package."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Timer

from check_docs import check_links


def check(root, image):
    windows = sys.platform == "win32"
    doc = Path("share/doc/treemcp")
    check_links(root / doc)
    integration = root / doc / "integrations/opencode-v2"
    skill = integration / ".opencode/skills/structural-search"
    config = json.loads((integration / "opencode.json").read_bytes())["mcp"]["servers"]["treemcp"]
    guide = "references/cli-call.md"
    workflows = "references/workflows.md"
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    if (any(f"]({ref})" not in body or not (skill / ref).is_file() for ref in (guide, workflows)) or
            "name: structural-search" not in body or "symbol_search" not in body or
            config["command"] != ["{env:TREEMCP_EXECUTABLE}", "--workspace-root", "{env:TREEMCP_PROJECT_ROOT}"] or config["cwd"] != "."):
        raise ValueError("Packaged OpenCode skill or server configuration mismatch")
    example = re.search(r"call structural_search --args - <<'JSON'\n([^\n]+)\nJSON",
                        (skill / guide).read_text(encoding="utf-8"))
    args = json.loads(example[1])
    prefix = []
    runtime = root
    env = os.environ.copy()
    if image:
        runtime = Path("C:/package" if windows else "/package")
        prefix = ["docker", "run", "--rm", "-i", "--network", "none",
                  "--volume", f"{root}:{runtime}:ro", "--workdir", str(runtime)]
    else:
        env = {k: v for k, v in env.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME")}
        env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32") if "SYSTEMROOT" in env else ""
    exe = runtime / "bin" / ("treemcp.exe" if windows else "treemcp")
    workspace = runtime / doc / "tests/fixtures/opencode"
    command = prefix + (["--entrypoint", str(exe), image] if image else [str(exe)])

    def run(*options, data=None):
        result = subprocess.run([*command, *options], input=data, text=True, encoding="utf-8",
                                capture_output=True, cwd=root, env=env, timeout=120)
        if result.returncode:
            raise RuntimeError(f"{options}: exit {result.returncode}\n{result.stderr}\n{result.stdout}")
        return result.stdout

    run("--self-check")
    frames = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {},
         "clientInfo": {"name": "package-check", "version": "1"}}},
        {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}},
    ]
    with subprocess.Popen([*command, "--workspace-root", str(workspace)], cwd=root, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8") as process:
        watchdog = Timer(120, process.kill)
        watchdog.start()
        try:
            def send(frame):
                process.stdin.write(json.dumps({"jsonrpc": "2.0", **frame}) + "\n")
                process.stdin.flush()

            def call(ident, name, arguments):
                send({"id": ident, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
                reply = json.loads(process.stdout.readline())
                if reply.get("id") != ident or reply.get("result", {}).get("isError"):
                    raise ValueError(f"Unexpected packaged {name} response: {reply}")
                return reply["result"]["structuredContent"]

            for frame in frames:
                send(frame)
            init, catalog = (json.loads(process.stdout.readline()) for _ in range(2))
            match = call(3, "check_workspace", {"projectRoot": str(workspace)})
            if not match["matches"] or not match["workspaceId"]:
                raise ValueError(f"Packaged project check failed: {match}")
            miss = call(4, "check_workspace", {"projectRoot": str(workspace.parent)})
            if miss != {"matches": False}:
                raise ValueError(f"Packaged project check matched a different root: {miss}")
            mcp_result = call(5, "structural_search", dict(args, workspaceId=match["workspaceId"]))
            outline_args = {"operation": "outline", "file": "src/worker.py"}
            outline = call(6, "symbol_search", dict(outline_args, projectRoot=str(workspace)))
            method = outline["evidence"]["entries"][1]
            graph_args = dict(outline_args, operation="callees", scope=".", target=method["qualifiedName"],
                              startByte=method["range"]["startByte"])
            graph = call(8, "symbol_search", dict(graph_args, projectRoot=str(workspace)))
            intent = dict(outline_args, operation="definitions", kinds="function")
            planned = call(9, "symbol_search", dict(intent, projectRoot=str(workspace)))
            node_args = dict(outline_args, operation="node_at", language="python", row=1, column=8, maxTextBytes=32)
            node = call(10, "symbol_search", dict(node_args, projectRoot=str(workspace)))
            metrics_args = dict(outline_args, operation="metrics", details=True)
            metrics = call(11, "symbol_search", dict(metrics_args, projectRoot=str(workspace)))
            explain_args = dict(language="python", query="(_) @item", explain=True)
            explained = call(12, "query_validate", explain_args)
            if call(7, "release_workspace", {"workspaceId": match["workspaceId"]}) != {"released": True}:
                raise ValueError("Packaged workspace release failed")
        finally:
            process.stdin.close()
            status = process.wait(timeout=120)
            watchdog.cancel()
        if status or process.stderr.read() or process.stdout.read():
            raise ValueError("Unexpected output or exit from packaged MCP server")
    expected = {"languages", "syntax_tree", "symbol_search", "query_validate", "structural_search", "batch_search",
                "check_workspace", "release_workspace"}
    names = [tool["name"] for tool in catalog["result"]["tools"]]
    if (init["id"] != 1 or init["result"]["protocolVersion"] != "2025-11-25" or
            catalog["id"] != 2 or set(names) != expected or len(names) != len(expected)):
        raise ValueError("Unexpected packaged MCP catalog or handshake")
    for name in ("check_workspace", "release_workspace", "symbol_search", "query_validate"):
        schema = json.loads((root / doc / f"schemas/{name}.json").read_bytes())
        if schema != next(tool for tool in catalog["result"]["tools"] if tool["name"] == name):
            raise ValueError(f"Packaged {name} schema disagrees with tools/list")
    cli_plan = json.loads(run("--workspace-root", str(workspace), "search", "definitions",
                              "--kind", "function", "--file", "src/worker.py"))
    if cli_plan != planned or planned["evidence"]["items"][0]["matches"][0]["name"] != "refresh":
        raise ValueError(f"Unexpected packaged plan: {planned}")
    cli_outline = json.loads(run("--workspace-root", str(workspace), "call", "symbol_search", "--args", "-",
                                 data=json.dumps(outline_args)))
    if cli_outline != outline or [e["qualifiedName"] for e in outline["evidence"]["entries"]] != ["Worker", "Worker.refresh"]:
        raise ValueError(f"Unexpected packaged skeleton: {outline}")
    cli_graph = json.loads(run("--workspace-root", str(workspace), "call", "symbol_search", "--args", "-",
                               data=json.dumps(graph_args)))
    if graph != cli_graph or graph["evidence"]["nodes"][0]["qualifiedName"] != "Worker.refresh":
        raise ValueError(f"Unexpected packaged graph: {graph}")
    for tool, options, expected_result in (("symbol_search", node_args, node),
                                            ("symbol_search", metrics_args, metrics),
                                            ("query_validate", explain_args, explained)):
        cli = json.loads(run("--workspace-root", str(workspace), "call", tool, "--args", "-",
                             data=json.dumps(options)))
        if cli != expected_result:
            raise ValueError(f"Packaged CLI and MCP results differ for {options}")
    hit = node["evidence"]["node"]
    if node["status"] != "complete" or (hit["type"], hit["field"], hit["text"]) != ("identifier", "name", "refresh"):
        raise ValueError(f"Unexpected packaged node: {node}")
    function, = metrics["evidence"]["functions"]
    if (metrics["status"] != "complete" or metrics["evidence"]["totals"]["codeLines"] != 3
            or (function["qualifiedName"], function["lines"], function["complexity"]) != ("Worker.refresh", 2, 1)):
        raise ValueError(f"Unexpected packaged metrics: {metrics}")
    pattern, = explained["explanation"]["patterns"]
    if not explained["valid"] or pattern["warnings"] != ["leadingWildcard"] or pattern["captures"][0]["name"] != "item":
        raise ValueError(f"Unexpected packaged query explanation: {explained}")
    result = json.loads(run("--workspace-root", str(workspace), "call", "structural_search", "--args", "-",
                            data=json.dumps(args)))
    match, = result["matches"]
    capture, = match["captures"]
    if (result != mcp_result or match["path"] != "src/worker.py" or capture["text"] != "refresh" or capture["textTruncated"] or
            match["capturesTruncated"] or any(result[k] for k in ("truncated", "incomplete", "hasSyntaxErrors"))):
        raise ValueError(f"Unexpected packaged CLI result: {result}")
    print("Package self-check, MCP catalog, workspace selection, searches, metrics and query explanation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--image", help="Run the executable inside this native runtime-only Docker image")
    options = parser.parse_args()
    check(options.root.resolve(), options.image)

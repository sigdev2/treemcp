"""Exercise the shipped example and stdio catalog in an extracted reference package."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def check(root, image):
    windows = sys.platform == "win32"
    doc = Path("share/doc/treemcp")
    integration = root / doc / "integrations/opencode-v2"
    skill = integration / ".opencode/skills/structural-search"
    config = json.loads((integration / "opencode.json").read_bytes())["mcp"]["servers"]["treemcp"]
    guide = "references/cli-call.md"
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    if (f"]({guide})" not in body or "name: structural-search" not in body or
            config["command"] != ["{env:TREEMCP_EXECUTABLE}", "--workspace-root", "."] or config["cwd"] != "."):
        raise ValueError("Packaged OpenCode skill or server configuration mismatch")
    example = re.search(r"call structural_search --args '([^'\n]+)'", (skill / guide).read_text(encoding="utf-8"))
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
    wire = "".join(json.dumps({"jsonrpc": "2.0", **f}) + "\n" for f in frames)
    init, catalog = map(json.loads, run("--workspace-root", str(workspace), data=wire).splitlines())
    expected = {"languages", "syntax_tree", "query_validate", "structural_search", "batch_search"}
    names = [tool["name"] for tool in catalog["result"]["tools"]]
    if (init["id"] != 1 or init["result"]["protocolVersion"] != "2025-11-25" or
            catalog["id"] != 2 or set(names) != expected or len(names) != len(expected)):
        raise ValueError("Unexpected packaged MCP catalog or handshake")
    result = json.loads(run("--workspace-root", str(workspace), "call", "structural_search", "--args", "-",
                            data=json.dumps(args)))
    match, = result["matches"]
    capture, = match["captures"]
    if (match["path"] != "src/worker.py" or capture["text"] != "refresh" or capture["textTruncated"] or
            match["capturesTruncated"] or any(result[k] for k in ("truncated", "incomplete", "hasSyntaxErrors"))):
        raise ValueError(f"Unexpected packaged CLI result: {result}")
    print("Self-check, five MCP tools, OpenCode configuration, skill reference and CLI capture 'refresh' passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--image", help="Run the executable inside this native runtime-only Docker image")
    options = parser.parse_args()
    check(options.root.resolve(), options.image)

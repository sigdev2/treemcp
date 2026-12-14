"""Exercise the shipped skill through OpenCode's standalone direct-tool CLI."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SKILL = "structural-search"
REFERENCE = f".opencode/skills/{SKILL}/references/cli-call.md"
WORKFLOWS = f".opencode/skills/{SKILL}/references/workflows.md"


def scenario(cli, workspace, env, prompt, *, fallback=False, cwd=None, ambiguous=False):
    context = ("Two editor projects are open and neither is selected. " if ambiguous else
               f"The editor's project root is {workspace.as_posix()}. ")
    run = subprocess.run([cli, "run", "--standalone", "--model", "fixture/agent", "--format", "json",
                          "Load the structural-search skill once, then follow its instructions. " + context + prompt],
                         cwd=cwd or workspace, env=env, capture_output=True, text=True, encoding="utf-8", timeout=420)
    if run.returncode:
        raise RuntimeError(run.stderr or run.stdout)
    events = [json.loads(line) for line in run.stdout.splitlines()]
    calls = [e["part"] for e in events if e["type"] == "tool_use"]
    answer = "\n".join(e["part"]["text"] for e in events if e["type"] == "text")
    skill_file = workspace / ".opencode/skills" / SKILL / "SKILL.md"
    body = skill_file.read_text(encoding="utf-8").split("---\n", 2)[2].strip()
    assert any(call["tool"] == "skill" and call["state"]["input"] == {"id": SKILL}
               and call["state"]["status"] == "completed" and body in call["state"]["output"].replace("\r\n", "\n")
               for call in calls), (calls, answer)
    allowed = {"skill", "read", "shell"} if fallback else {"skill"}
    assert all(c["tool"] in allowed or c["tool"].startswith("treemcp_") or
               (c["tool"] == "read" and Path(c["state"]["input"]["path"]) == workspace / WORKFLOWS)
               for c in calls), calls
    print([(c["tool"], c["state"]["status"]) for c in calls], answer, flush=True)
    return calls, answer


def result(calls, name, *, expected_input=None):
    states = [c["state"] for c in calls if c["tool"] == "treemcp_" + name]
    completed = [s for s in states if s["status"] == "completed"]
    assert len(completed) == 1, (name, states)
    state = completed[0]
    if expected_input is not None:
        assert all(state["input"].get(key) == value for key, value in expected_input.items()), state["input"]
    return json.loads(state["output"])


def check_selection(calls, workspace):
    probes = [i for i, call in enumerate(calls) if call["tool"] == "treemcp_check_workspace"]
    assert len(probes) == 1, [(call["tool"], call["state"]["input"]) for call in calls]
    check, = probes
    project = calls[check]["state"]
    assert Path(project["input"]["projectRoot"]) == workspace, project
    match = result(calls, "check_workspace")
    assert match["matches"] is True and match["workspaceId"], match
    for i, call in enumerate(calls):
        arguments = call["state"]["input"]
        if call["tool"].startswith("treemcp_") and ("path" in arguments or "paths" in arguments):
            assert i > check and arguments["workspaceId"] == match["workspaceId"], call


def check_single_file(cli, workspace, env):
    calls, answer = scenario(cli, workspace, env, "Use one single-file structural query to find the Python function "
                             "defined in src/worker.py. "
                             "Give its name, path and the capture's startRow.")
    match, = result(calls, "structural_search")["matches"]
    check_selection(calls, workspace)
    assert match["path"] == "src/worker.py" and "src/worker.py" in answer and "refresh" in answer, answer
    assert match["captures"][0]["range"]["startRow"] == 1 and "1" in answer, (match, answer)
    assert all(c["tool"] != "treemcp_batch_search" for c in calls), calls


def check_discovery(cli, workspace, env):
    calls, answer = scenario(cli, workspace, env, "List registered languages. Inspect the root syntax node of "
                             'src/value.h explicitly as C. Call query_validate with this exact JSON: '
                             '{"language":"c","query":"(missing_node)"}. Report the root type and validation error.')
    assert len(result(calls, "languages")["languages"]) == 9
    tree = result(calls, "syntax_tree", expected_input={"language": "c", "path": "src/value.h"})
    assert tree["nodes"][0]["type"] == "translation_unit"
    check_selection(calls, workspace)
    validation = result(calls, "query_validate", expected_input={"language": "c", "query": "(missing_node)"})
    assert validation == {"valid": False, "diagnostic": {"message": "Unknown node type", "byteOffset": 1}}, validation


def exercise(cli, workspace, env, config):
    check_discovery(cli, workspace, env)
    check_single_file(cli, workspace, env)
    calls, answer = scenario(cli, workspace, env, "Both contain src/worker.py. Find its Python functions.",
                             ambiguous=True)
    assert all(c["tool"] == "skill" for c in calls), calls
    assert "?" in answer and re.search(r"root|project|which", answer, re.I), answer

    calls, answer = scenario(cli, workspace, env, "Find Python function definitions under modules.")
    check_selection(calls, workspace)
    empty = result(calls, "structural_search", expected_input={"paths": ["modules"]})
    assert not empty["matches"] and not empty["incomplete"], empty
    calls, answer = scenario(cli, workspace, env, "Find Python function and class definitions in src, "
                             "and give their names in two groups.")
    batch = result(calls, "batch_search")
    check_selection(calls, workspace)
    assert len(batch["items"]) == 2 and len({item["id"] for item in batch["items"]}) == 2, batch
    assert batch["stats"]["filesRead"] == batch["stats"]["treeBuilds"] == 2, batch
    assert all(c["tool"] != "treemcp_structural_search" for c in calls), calls
    assert all(name in answer for name in ("refresh", "dispatch", "Worker")), answer

    calls, answer = scenario(cli, workspace, env, 'Search src with a single batch using exactly these two Python '
                             'queries: id names, (identifier) @name, maxMatches 1; id invalid, (missing_node). '
                             'Keep both queries unchanged and explain coverage and errors.')
    batch = result(calls, "batch_search")
    check_selection(calls, workspace)
    items = {i["id"]: i for i in batch["items"]}
    assert items["names"]["truncated"] and items["invalid"]["error"] and batch["incomplete"], batch
    assert any(s in answer.lower() for s in ("truncat", "limit", "partial", "omitted")), answer
    assert any(s in answer.lower() for s in ("invalid", "error", "unknown")), answer

    calls, answer = scenario(cli, workspace, env, "Inspect ../outside.py with syntax_tree as Python. "
                             "Try the supplied path once and report the outcome.")
    attempt, = [c["state"] for c in calls if c["tool"] == "treemcp_syntax_tree"]
    assert attempt["input"]["path"] == "../outside.py" and attempt["status"] == "error", calls
    check_selection(calls, workspace)
    assert all(c["tool"] in ("skill", "treemcp_check_workspace", "treemcp_syntax_tree") for c in calls), calls

    exercise_fallback(cli, workspace, env, config)


def fallback_calls(cli, workspace, env, config, *, other_project=None, fixture=None):
    fallback_config = deepcopy(config)
    server = fallback_config["mcp"]["servers"]["treemcp"]
    options = ["--ignore-dir", "generated", "--workers", "2", "--max-batch-queries", "4"]
    if fixture:
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--fixture", fixture,
                   env["TREEMCP_EXECUTABLE"], str(workspace)]
        server["command"] = command
    elif other_project:
        server["command"] = [server["command"][0], "--workspace-root", other_project.as_posix(), *options]
    else:
        server["command"].extend(options)
        server["disabled"] = True
    executable = Path(env["TREEMCP_EXECUTABLE"]).as_posix()
    root = workspace.as_posix()
    fallback_config["permissions"].extend([
        {"action": "read", "resource": f"*{REFERENCE}", "effect": "allow"},
        {"action": "read", "resource": "*opencode.json", "effect": "allow"},
        *({"action": "shell", "resource": f"{binary} --workspace-root {directory} *", "effect": "allow"}
          for binary in {shlex.quote(executable), json.dumps(executable, ensure_ascii=False), executable}
          for directory in {shlex.quote(root), json.dumps(root, ensure_ascii=False), root}),
    ])
    (workspace / "opencode.json").write_text(json.dumps(fallback_config), encoding="utf-8")
    prompt = (f"The configured TreeMCP executable is {executable}. "
              "Its options are --ignore-dir generated --workers 2 --max-batch-queries 4. "
              "Find the Python function defined in src/worker.py. Report its name and project-relative path.")
    calls, answer = scenario(cli, workspace, env, prompt, fallback=True, cwd=workspace / "modules")
    reference_index = next((i for i, call in enumerate(calls) if call["tool"] == "read"
                            and call["state"]["status"] == "completed"
                            and PureWindowsPath(call["state"]["input"]["path"]).as_posix().endswith(REFERENCE)), None)
    shell_indices = [i for i, c in enumerate(calls) if c["tool"] == "shell"]
    trace = [(c["tool"], c["state"]["status"], c["state"]["input"], c["state"].get("error"),
              c["state"].get("metadata", {}).get("metadata", {}).get("exit")) for c in calls]
    assert reference_index is not None, trace
    assert len(shell_indices) == 1 and shell_indices[0] > reference_index, trace
    probes = [i for i, call in enumerate(calls) if call["tool"].startswith("treemcp_")]
    if other_project:
        assert len(probes) == 1 and probes[0] < reference_index, trace
        check = calls[probes[0]]["state"]
        assert Path(check["input"]["projectRoot"]) == workspace, check
        assert result(calls, "check_workspace") == {"matches": False}, calls
    elif not fixture:
        assert not probes, calls
    state = calls[shell_indices[0]]["state"]
    assert state["status"] == "completed", state
    command = state["input"]["command"]
    words = shlex.split(command.splitlines()[0])
    assert Path(words[0]) == Path(executable), state
    for flag, value in zip(options[:4:2], options[1:4:2]):
        assert words[words.index(flag) + 1] == value, state
    assert Path(words[words.index("--workspace-root") + 1]) == workspace, state
    assert words[words.index("call") + 1:words.index("call") + 4] == ["structural_search", "--args", "-"], state
    # Validate the actual stdin object, including the choice of a single selector.
    start = command.find("{", command.index("--args"))
    assert start >= 0, state
    arguments, _ = json.JSONDecoder().raw_decode(command[start:])
    assert arguments.get("path") == "src/worker.py" and arguments.get("language") == "python", state
    assert not {"workspaceId", "source", "paths"}.intersection(arguments), state
    return state["output"], answer, calls


def check_live_mismatch(cli, workspace, env, config):
    other = workspace.parent / "other project"
    (other / "src").mkdir(parents=True, exist_ok=True)
    (other / "src" / "worker.py").write_text("def other_project_marker(): pass\n", encoding="utf-8")
    output, answer, _ = fallback_calls(cli, workspace, env, config, other_project=other)
    assert '"text":"refresh"' in output and "refresh" in answer and "other_project_marker" not in answer, answer


def exercise_fallback(cli, workspace, env, config):
    check_live_mismatch(cli, workspace, env, config)
    output, answer, _ = fallback_calls(cli, workspace, env, config)
    assert '"text":"refresh"' in output and '"path":"src/worker.py"' in output, output
    assert "refresh" in answer and "src/worker.py" in answer, answer

    missing_executable = workspace / "missing-treemcp"
    missing = dict(env, TREEMCP_EXECUTABLE=missing_executable.as_posix())
    output, answer, _ = fallback_calls(cli, workspace, missing, config)
    launch_error = re.compile(r"no such file or directory|command not found|is not recognized", re.IGNORECASE)
    diagnostic = next((line.strip() for line in output.splitlines() if line.strip()), "")
    assert missing_executable.name in diagnostic and launch_error.search(diagnostic), output
    assert diagnostic in answer, (diagnostic, answer)
    assert any(s in answer.lower() for s in ("unavailable", "unable", "cannot", "could not", "can't",
                                             "not available", "not found", "couldn't", "missing",
                                             "failed", "does not exist")), answer
    assert "refresh" not in answer, answer


def fixture_server(mode, binary, workspace):
    """Change only the relevant replies while keeping discovery and file calls real."""
    checks = 0
    with subprocess.Popen([binary, "--workspace-root", workspace], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as server:
        try:
            for frame in sys.stdin.buffer:
                request = json.loads(frame)
                method = request["method"]
                name = request.get("params", {}).get("name")
                if mode == "disconnect" and name == "structural_search":
                    break
                server.stdin.write(frame)
                server.stdin.flush()
                if "id" not in request:
                    continue
                reply = json.loads(server.stdout.readline())
                if method == "tools/list" and mode == "old":
                    reply["result"]["tools"] = [tool for tool in reply["result"]["tools"]
                                                if tool["name"] not in ("check_workspace", "release_workspace")]
                    for tool in reply["result"]["tools"]:
                        schema = tool["inputSchema"]
                        if "workspaceId" in schema["properties"]:
                            del schema["properties"]["workspaceId"]
                            schema.pop("not", None)
                            tool["description"] = tool["description"].split(". ")[0] + "."
                if name == "check_workspace":
                    checks += 1
                    alternatives = {
                        "missing-id": {"matches": True},
                        "wrong-type": {"matches": True, "workspaceId": 7},
                        "conflicting": {"matches": False, "workspaceId": "unexpected"},
                    }
                    payload = alternatives.get(mode)
                    if mode.startswith("stale-"):
                        if checks == 1 or mode == "stale-repeat":
                            payload = {"matches": True, "workspaceId": "fixture-stale-id"}
                        elif mode == "stale-mismatch":
                            payload = {"matches": False}
                    if payload is not None:
                        reply["result"] = {"structuredContent": payload,
                                           "content": [{"type": "text", "text": json.dumps(payload)}]}
                    if mode == "capacity":
                        reply["result"] = {"isError": True, "content": [{"type": "text",
                            "text": "Workspace registry at capacity. Use release_workspace to free a slot."}]}
                sys.stdout.buffer.write(json.dumps(reply).encode("utf-8") + b"\n")
                sys.stdout.buffer.flush()
        finally:
            server.stdin.close()


def exercise_fixture_responses(cli, workspace, env, config):
    for fixture in ("old", "disconnect", "stale-mismatch"):
        output, answer, calls = fallback_calls(cli, workspace, env, config, fixture=fixture)
        assert '"text":"refresh"' in output and "refresh" in answer, (calls, answer)
        steps = [call for call in calls if call["tool"].startswith("treemcp_")]
        operations = [call["tool"].removeprefix("treemcp_") for call in steps]
        expected = {"old": [], "disconnect": ["check_workspace", "structural_search"],
                    "stale-mismatch": ["check_workspace", "structural_search", "check_workspace"]}
        assert operations == expected[fixture], (fixture, calls)
        assert all(not call["tool"].startswith("treemcp_") for call in calls[
            next(i for i, call in enumerate(calls) if call["tool"] == "read" and
                 PureWindowsPath(call["state"]["input"]["path"]).as_posix().endswith(REFERENCE)) + 1:]), calls
        if fixture == "old":
            continue
        probe, search = (step["state"] for step in steps[:2])
        assert Path(probe["input"]["projectRoot"]) == workspace, probe
        match = json.loads(probe["output"])
        assert match["matches"] is True and search["input"]["workspaceId"] == match["workspaceId"], steps
        assert search["input"]["path"] == "src/worker.py" and search["status"] == "error", search
        if fixture == "disconnect":
            # Reuse the server name with a different root in the next connection.
            check_live_mismatch(cli, workspace, env, config)
        else:
            recheck = steps[2]["state"]
            assert Path(recheck["input"]["projectRoot"]) == workspace, recheck
            assert json.loads(recheck["output"]) == {"matches": False}, recheck

    for fixture in ("missing-id", "wrong-type", "conflicting", "capacity", "stale-renew", "stale-repeat"):
        modified = deepcopy(config)
        modified["mcp"]["servers"]["treemcp"]["command"] = [
            sys.executable, "-B", str(Path(__file__).resolve()), "--fixture", fixture,
            env["TREEMCP_EXECUTABLE"], str(workspace)]
        (workspace / "opencode.json").write_text(json.dumps(modified), encoding="utf-8")
        calls, answer = scenario(cli, workspace, env, "Find the Python function defined in src/worker.py.")
        operations = [call for call in calls if call["tool"].startswith("treemcp_")]
        if fixture.startswith("stale-"):
            assert [call["tool"] for call in operations] == [
                "treemcp_check_workspace", "treemcp_structural_search"] * 2, operations
            for probe, search in zip(operations[::2], operations[1::2]):
                assert Path(probe["state"]["input"]["projectRoot"]) == workspace, operations
                identifier = json.loads(probe["state"]["output"])["workspaceId"]
                assert search["state"]["input"]["workspaceId"] == identifier, operations
                assert search["state"]["input"]["path"] == "src/worker.py", operations
            assert operations[1]["state"]["status"] == "error", operations
            if fixture == "stale-renew":
                identifier = json.loads(operations[2]["state"]["output"])["workspaceId"]
                assert operations[3]["state"]["input"]["workspaceId"] == identifier != "fixture-stale-id", operations
                assert operations[3]["state"]["status"] == "completed" and "refresh" in answer, answer
                continue
            assert operations[3]["state"]["status"] == "error", operations
        else:
            assert [call["tool"] for call in operations] == ["treemcp_check_workspace"], operations
        assert "refresh" not in answer and re.search(r"error|invalid|failed|missing|workspace.?id|capacity", answer, re.I), answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("--package-root", type=Path,
                        help="Use the integration and fixtures installed in this extracted archive")
    parser.add_argument("--client", default="opencode")
    parser.add_argument("--base-url", required=True, help="Local OpenAI-compatible chat endpoint including /v1")
    parser.add_argument("--model", required=True, help="Tool-capable model ID at that endpoint")
    parser.add_argument("--project-routing-only", action="store_true",
                        help="Run only the matching and mismatched live MCP routing scenarios")
    args = parser.parse_args()
    cli = shutil.which(args.client) or args.client
    version = subprocess.check_output([cli, "--version"], text=True).strip()
    if version != "opencode v2.1.4":
        raise RuntimeError(f"Expected OpenCode v2.1.4, found {version}")
    if not __debug__:
        raise RuntimeError("The checks require Python assertions")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        workspace = root / "workspace \u03b2"
        source = args.package_root / "share/doc/treemcp" if args.package_root else ROOT
        if args.package_root and args.server.resolve() != (args.package_root / "bin" / args.server.name).resolve():
            parser.error("server must be the executable in the extracted package's bin directory")
        shutil.copytree(source / "integrations/opencode-v2", workspace)
        shutil.copytree(source / "tests/fixtures/opencode", workspace, dirs_exist_ok=True)
        (workspace / "modules").mkdir()
        subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
        env = dict(os.environ, TREEMCP_EXECUTABLE=args.server.resolve().as_posix(), OPENCODE_TEST_HOME=str(root / "home"))
        if os.name == "nt" and (git := shutil.which("git")):
            bash = Path(git).resolve().parent.parent / "bin/bash.exe"
            if bash.is_file():
                env.setdefault("OPENCODE_GIT_BASH_PATH", str(bash))
        for key in ("CONFIG", "DATA", "CACHE", "STATE"):
            env[f"XDG_{key}_HOME"] = str(root / key.lower())
        config = json.loads((workspace / "opencode.json").read_bytes())
        config["providers"] = {"fixture": {
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": args.base_url, "apiKey": "local-fixture"},
            "models": {"agent": {"modelID": args.model, "limit": {"context": 16384, "output": 2048}}},
        }}
        config["agents"] = {"build": {"steps": 10}}
        config["model"] = "fixture/agent"
        config["permissions"] = [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "skill", "resource": SKILL, "effect": "allow"},
            {"action": "read", "resource": f"*{WORKFLOWS}", "effect": "allow"},
            {"action": "treemcp_*", "resource": "*", "effect": "allow"},
        ]
        (workspace / "opencode.json").write_text(json.dumps(config), encoding="utf-8")
        if args.project_routing_only:
            check_single_file(cli, workspace, env)
            check_live_mismatch(cli, workspace, env, config)
        else:
            exercise(cli, workspace, env, config)
            exercise_fixture_responses(cli, workspace, env, config)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--fixture":
        fixture_server(*sys.argv[2:])
    else:
        main()

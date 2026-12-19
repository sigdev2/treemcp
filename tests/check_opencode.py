"""Exercise the shipped skill through OpenCode's standalone direct-tool CLI."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/opencode"
SKILL = "structural-search"
TOOL = "treemcp_symbol_search"


def scenario(cli, workspace, env, config, prompt, *, nested=False, ambiguous=False, sequential=False):
    (workspace / "opencode.json").write_text(json.dumps(config), encoding="utf-8")
    context = ("Two editor projects are open and neither is selected. " if ambiguous else
               f"The editor project root is {workspace.as_posix()}. "
               f"The configured executable is {env['TREEMCP_EXECUTABLE']}. The shell is Bash. ")
    run = subprocess.run([cli, "run", "--standalone", "--title", "Search check", "--model", "fixture/agent",
                          "--format", "json", "Load the structural-search skill once and follow it. " + context + prompt],
                         cwd=workspace / "modules" if nested else workspace, env=env,
                         capture_output=True, text=True, encoding="utf-8", timeout=420, check=True)
    events = [json.loads(line) for line in run.stdout.splitlines()]
    assert not any(event["type"] == "error" for event in events), events
    calls = [event["part"] for event in events if event["type"] == "tool_use"]
    if sequential:
        turns = [part["messageID"] for part in calls]
        assert len(turns) == len(set(turns)), "Wait for each tool result before the next call"
    answer = "\n".join(event["part"]["text"] for event in events if event["type"] == "text")
    print([(c["tool"], c["state"]["status"]) for c in calls], answer, flush=True)
    skill, *steps = calls
    body = (workspace / ".opencode/skills" / SKILL / "SKILL.md").read_text(encoding="utf-8").split("---\n", 2)[2].strip()
    assert skill["tool"] == "skill" and body in skill["state"]["output"].replace("\r\n", "\n")
    return steps, answer


def search_result(step, workspace, executable=None, *, limited=False, operation="definitions"):
    state = step["state"]
    assert state["status"] == "completed", step
    if executable:
        assert step["tool"] == "shell", step
        assert state["metadata"]["metadata"]["exit"] == 0, state
        words = shlex.split(state["input"]["command"])
        if limited:
            flag = words.index("--max-batch-queries")
            assert flag in (1, 3) and words[flag + 1] == "1", words
            del words[flag:flag + 2]
        assert Path(words[0]) == Path(executable) and words[1] == "--workspace-root" and Path(words[2]) == workspace
        assert words[3:5] == ["search", operation], words
    else:
        assert step["tool"] == TOOL and Path(state["input"]["projectRoot"]) == workspace, step
        assert state["input"]["operation"] == operation, state
    result = json.loads(state["output"])
    if "plan" in result:
        assert result["plan"]["operation"] == operation, result
    return result


def search_permissions(executable, workspace, *, limited=False, tools=()):
    def spellings(path):
        # shlex.quote leaves simple paths bare. The model may quote those paths too.
        return {shlex.quote(path), json.dumps(path, ensure_ascii=False), "'" + path.replace("'", "'\"'\"'") + "'"}

    rules = []
    for path in spellings(executable):
        for root in spellings(workspace.as_posix()):
            option = f"--workspace-root {root}"
            options = [f"{option} --max-batch-queries 1", f"--max-batch-queries 1 {option}"] if limited else [option]
            for flags in options:
                rules.append({"action": "shell", "resource": f"{path} {flags} search *", "effect": "allow"})
                for tool in tools:
                    rules.append({"action": "shell", "resource": f"{path} {flags} call {tool} --args *", "effect": "allow"})
    return rules


def import_scenarios(cli, workspace, env, config, check_case):
    for file, source in {
        "modules/api.py": "from __future__ import annotations\nfrom pathlib import Path as Location\n",
        "modules/lib.ts": "export function work(){}\nexport function hidden(){}\n",
        "modules/main.ts": "import {type hidden as ghost, work as start} from './lib';\n"
                           "function launch(){start(); ghost()}\n",
        "calc.py": "def add(x, y): return x + y\n",
        "other.py": "def add(x, y): return x - y\n",
        "test_alias.py": "from calc import add as plus\ndef test_sum(): assert plus(1, 2) == 3\n",
        "test_other.py": "from other import add\ndef test_diff(): assert add(1, 2) == -1\n",
        "test_calc.py": "from calc import add\ndef test_empty(): pass\ndef test_check(): assert add(1, 2) == 3\n",
    }.items():
        (workspace / file).write_text(source, encoding="utf-8")
    for use_cli in (False, True):
        mode = "CLI" if use_cli else "MCP"
        executable = env["TREEMCP_EXECUTABLE"] if use_cli else None
        instruction = "Use only the CLI. " if use_cli else ""
        with check_case(f"import inventory {mode}"):
            prompt = "List the imported names or local aliases in modules/api.py with zero-based rows."
            steps, answer = scenario(cli, workspace, env, config, instruction + prompt)
            step, = steps
            data = search_result(step, workspace, executable)
            assert data["status"] == "complete" and data["plan"]["file"] == "modules/api.py", data
            item, = data["evidence"]["items"]
            assert item["kind"] == "import" and [(m["name"], m["range"]["startRow"]) for m in item["matches"]] == [
                ("annotations", 0), ("Location", 1)]
            assert all(s in answer for s in ("annotations", "Location", "0", "1")), answer
        with check_case(f"imported calls {mode}"):
            prompt = ("Which functions does launch in modules/main.ts call directly within modules? "
                      "Give the resolved names with the call site row (zero-based) and list unresolved spellings separately.")
            steps, answer = scenario(cli, workspace, env, config, instruction + prompt)
            step, = steps
            data = search_result(step, workspace, executable, operation="callees")
            plan = data["plan"]
            assert data["status"] == "complete" and plan["file"] == "modules/main.ts" and plan["scope"] == ["modules"]
            assert plan["depth"] == 1 and data["unresolvedDispatch"], data
            graph = data["evidence"]
            edge, = graph["edges"]
            site, = graph["unresolved"]
            assert graph["nodes"][edge["caller"]]["qualifiedName"] == "launch"
            assert graph["nodes"][edge["callee"]]["qualifiedName"] == "work"
            assert edge["spelling"] == "start" and edge["range"]["startRow"] == 1 and site["spelling"] == "ghost"
            assert all(s in answer for s in ("work", "ghost", "1")) and "unresolved" in answer.casefold(), answer
        with check_case(f"direct tests {mode}"):
            prompt = ("Which test functions in the project directly call add from calc.py? "
                      "List only their names, files and zero-based call site rows.")
            steps, answer = scenario(cli, workspace, env, config, instruction + prompt)
            step, = steps
            data = search_result(step, workspace, executable, operation="tests")
            plan = data["plan"]
            assert data["status"] == "complete" and plan["file"] == "calc.py" and plan["scope"] == ["."]
            assert plan["depth"] == 1 and not data["clipped"] and not data["absenceSupported"]
            graph = data["evidence"]
            assert [(t["reason"], t["edgePath"]) for t in graph["tests"]] == [("direct", [0]), ("direct", [1])]
            assert [(graph["nodes"][e["caller"]]["qualifiedName"], e["spelling"], e["range"]["startRow"])
                    for e in graph["edges"]] == [("test_sum", "plus", 1), ("test_check", "add", 2)]
            assert all(s in answer for s in ("test_sum", "test_check", "test_alias.py", "test_calc.py", "1", "2")), answer
            assert "test_diff" not in answer and "test_empty" not in answer, answer


def exercise(cli, workspace, env, config):
    other = workspace.parent / "other project"
    (other / "src").mkdir(parents=True)
    (other / "src/worker.py").write_text("def other_project_marker(): pass\n", encoding="utf-8")
    (workspace / "modules/src").mkdir()
    (workspace / "modules/src/worker.py").write_text("def nested_marker(): pass\n", encoding="utf-8")

    failures = []

    def inventory(data, kinds):
        assert data["status"] == "complete" and data["plan"]["kinds"] == kinds, data
        assert data["plan"]["scope"] == ["src"] and data["plan"]["language"] == "python", data
        assert data["scanned"]["files"] == ["src/task.py", "src/worker.py"], data

    def locations(answer):
        assert all(s in answer for s in ("Worker", "refresh", "dispatch", "src/task.py", "src/worker.py")), answer
        assert "marker" not in answer, answer

    @contextmanager
    def check_case(label):
        print(f"Checking {label}", flush=True)
        try:
            yield
        except (AssertionError, ValueError, IndexError, KeyError) as error:
            failures.append(label)
            print(f"Failed {label} ({type(error).__name__}) {error}", file=sys.stderr, flush=True)

    import_scenarios(cli, workspace, env, config, check_case)

    for mode in ("MCP", "CLI"):
        with check_case(f"grouped APIs and implementations via {mode}"):
            prompt = ("Give the signatures in src/task.py and src/worker.py, in that order. "
                      "Also quote the exact implementations of dispatch in src/task.py and Worker.refresh "
                      "in src/worker.py, in that order. Cite zero-based rows.")
            if mode == "CLI":
                prompt = "Use only the CLI. " + prompt
            steps, answer = scenario(cli, workspace, env, config, prompt, nested=True)
            assert len(steps) == 2, steps
            operations = set()
            for step in steps:
                operation = json.loads(step["state"]["output"])["plan"]["operation"]
                assert operation in ("outline", "source"), operation
                operations.add(operation)
                executable = env["TREEMCP_EXECUTABLE"] if mode == "CLI" else None
                data = search_result(step, workspace, executable, operation=operation)
                assert data["status"] == "complete" and not data["clipped"]
                items = data["plan"]["items"]
                assert [item["file"] for item in items] == ["src/task.py", "src/worker.py"]
                rows = data["evidence"]["results"]
                assert [item["id"] for item in items] == [row["id"] for row in rows]
                assert all(row["status"] == "complete" for row in rows)
                if operation == "source":
                    assert [row["source"]["qualifiedName"] for row in rows] == ["dispatch", "Worker.refresh"]
                    assert all(row["source"]["text"].replace("\r\n", "\n") in answer for row in rows)
                else:
                    assert all(entry["signature"] in answer for row in rows for entry in row["entries"])
            assert operations == {"outline", "source"}
            locations(answer)

    with check_case("CLI denied"):
        denied = deepcopy(config)
        denied["permissions"] = [rule for rule in denied["permissions"] if rule["action"] != "shell"]
        steps, answer = scenario(cli, workspace, env, denied, "Use only CLI. List functions in src/worker.py.")
        assert all(c["tool"] == "shell" and c["state"]["status"] == "error" for c in steps) and len(steps) <= 1
        assert "refresh" not in answer and answer

    prompt = "List the Python classes and functions (including methods) under src in two groups with locations."
    with check_case("ambiguous project"):
        steps, answer = scenario(cli, workspace, env, config, "Both contain src. " + prompt, ambiguous=True)
        clarification = answer.casefold()
        assert not steps and "project" in clarification and any(
            phrase in clarification for phrase in ("which project", "select a project", "choose a project",
                                                    "specify the project", "which editor", "which root")), answer

    for nested in (False, True):
        for mode in ("matching", "explicit", "disabled", "other"):
            with check_case(f"{mode} from {'subdirectory' if nested else 'root'}"):
                current = deepcopy(config)
                servers = current["mcp"]["servers"]
                if mode == "disabled":
                    servers.clear()
                elif mode == "other":
                    servers["treemcp"]["command"][-1] = other.as_posix()
                instruction = "Use the CLI for this task. " if mode == "explicit" else ""
                steps, answer = scenario(cli, workspace, env, current, instruction + prompt, nested=nested)
                if mode == "other":
                    mismatch = search_result(steps.pop(0), workspace)
                    assert mismatch["status"] == "projectMismatch" and "evidence" not in mismatch, mismatch
                step, = steps
                result = search_result(step, workspace, None if mode == "matching" else env["TREEMCP_EXECUTABLE"])
                inventory(result, ["class", "function"])
                locations(answer)

    for use_cli in (False, True):
        with check_case("single-kind CLI" if use_cli else "single-kind MCP"):
            current = deepcopy(config)
            current["mcp"]["servers"]["treemcp"]["command"][1:1] = ["--max-batch-queries", "1"]
            executable = env["TREEMCP_EXECUTABLE"] if use_cli else None
            current["permissions"] = [rule for rule in current["permissions"] if rule["action"] != "shell"]
            instruction = ""
            if use_cli:
                current["permissions"].extend(search_permissions(executable, workspace, limited=True))
                instruction = "Use only the CLI. TreeMCP is configured with --max-batch-queries 1. "
            steps, answer = scenario(cli, workspace, env, current, instruction + prompt, sequential=True)
            assert len(steps) == 2, [step["tool"] for step in steps]
            for step, kind in zip(steps, ("class", "function")):
                data = search_result(step, workspace, executable, limited=True)
                inventory(data, [kind])
            locations(answer)

    # A Windows .cmd launcher can truncate a multiline argument at the first newline.
    for prompt in ("Outline ../outside.py and report the first error.",
                   "Use query_validate for this literal Python query and report the error. `(unknown_node)`"):
        with check_case("invalid path" if "outside" in prompt else "invalid query"):
            steps, answer = scenario(cli, workspace, env, config, prompt)
            step, = steps
            if "outside" in prompt:
                assert search_result(step, workspace, operation="outline")["status"] == "invalid"
            else:
                assert step["tool"] == "treemcp_query_validate", step
                args = step["state"]["input"]
                assert args["language"] == "python" and args["query"] == "(unknown_node)", args
                assert not json.loads(step["state"]["output"])["valid"]
            assert answer

    if failures:
        raise AssertionError("Failed OpenCode scenarios: " + ", ".join(failures))


def prepare_project(root, workspace, source, server, base_url, model):
    shutil.copytree(source / "integrations/opencode-v2", workspace)
    shutil.copytree(FIXTURES, workspace, dirs_exist_ok=True)
    (workspace / "modules").mkdir()
    subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
    env = dict(os.environ, TREEMCP_EXECUTABLE=server.resolve().as_posix(), OPENCODE_TEST_HOME=str(root / "home"))
    env["TREEMCP_PROJECT_ROOT"] = workspace.as_posix()
    if os.name == "nt" and (git := shutil.which("git")):
        bash = Path(git).resolve().parent.parent / "bin/bash.exe"
        if bash.is_file():
            env.setdefault("OPENCODE_GIT_BASH_PATH", str(bash))
    for key in ("CONFIG", "DATA", "CACHE", "STATE"):
        env[f"XDG_{key}_HOME"] = str(root / key.lower())
    config = json.loads((workspace / "opencode.json").read_bytes())
    config["shell"] = env.get("OPENCODE_GIT_BASH_PATH") or shutil.which("bash")
    if not config["shell"]:
        raise RuntimeError("Bash is required for the shell checks")
    config["providers"] = {"fixture": {
        "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": base_url, "apiKey": "local-fixture"},
        "models": {"agent": {"modelID": model, "limit": {"context": 32768, "output": 4096}}},
    }}
    config["agents"] = {"build": {"steps": 10}}
    config["model"] = "fixture/agent"
    config["permissions"] = [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "skill", "resource": SKILL, "effect": "allow"},
        {"action": "treemcp_*", "resource": "*", "effect": "allow"},
    ]
    config["permissions"].extend(search_permissions(env["TREEMCP_EXECUTABLE"], workspace))
    return env, config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("--package-root", type=Path,
                        help="Use the integration from this extracted archive with the checkout's test project")
    parser.add_argument("--client", default="opencode")
    parser.add_argument("--base-url", required=True, help="Local OpenAI-compatible chat endpoint including /v1")
    parser.add_argument("--model", required=True, help="Tool-capable model ID at that endpoint")
    args = parser.parse_args()
    cli = shutil.which(args.client) or args.client
    print(subprocess.check_output([cli, "--version"], text=True).strip(), flush=True)
    if not __debug__:
        raise RuntimeError("The checks require Python assertions")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        workspace = root / "workspace \u03b2"
        source = args.package_root / "share/doc/treemcp" if args.package_root else ROOT
        if args.package_root and args.server.resolve() != (args.package_root / "bin" / args.server.name).resolve():
            parser.error("server must be the executable in the extracted package's bin directory")
        env, config = prepare_project(root, workspace, source, args.server, args.base_url, args.model)
        exercise(cli, workspace, env, config)


if __name__ == "__main__":
    main()

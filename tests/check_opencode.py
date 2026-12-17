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
SKILL = "structural-search"
TOOL = "treemcp_symbol_search"


def scenario(cli, workspace, env, config, prompt, *, nested=False, ambiguous=False):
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
    answer = "\n".join(event["part"]["text"] for event in events if event["type"] == "text")
    print([(c["tool"], c["state"]["status"]) for c in calls], answer, flush=True)
    skill, *steps = calls
    body = (workspace / ".opencode/skills" / SKILL / "SKILL.md").read_text(encoding="utf-8").split("---\n", 2)[2].strip()
    assert skill["tool"] == "skill" and body in skill["state"]["output"].replace("\r\n", "\n")
    return steps, answer


def search_result(step, workspace, executable=None):
    state = step["state"]
    assert state["status"] == "completed", step
    if executable:
        assert step["tool"] == "shell", step
        words = shlex.split(state["input"]["command"])
        assert Path(words[0]) == Path(executable) and words[1] == "--workspace-root" and Path(words[2]) == workspace
        assert words[3:5] == ["search", "definitions"], words
    else:
        assert step["tool"] == TOOL and Path(state["input"]["projectRoot"]) == workspace, step
    return json.loads(state["output"])


def exercise(cli, workspace, env, config):
    other = workspace.parent / "other project"
    (other / "src").mkdir(parents=True)
    (other / "src/worker.py").write_text("def other_project_marker(): pass\n", encoding="utf-8")
    (workspace / "modules/src").mkdir()
    (workspace / "modules/src/worker.py").write_text("def nested_marker(): pass\n", encoding="utf-8")

    failures = []

    @contextmanager
    def check_case(label):
        print(f"Checking {label}", flush=True)
        try:
            yield
        except (AssertionError, ValueError, IndexError, KeyError) as error:
            failures.append(label)
            print(f"Failed {label} ({type(error).__name__}) {error}", file=sys.stderr, flush=True)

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
                assert result["status"] == "complete" and result["plan"]["kinds"] == ["class", "function"], result
                assert result["plan"]["scope"] == ["src"] and result["plan"]["language"] == "python", result
                assert result["scanned"]["files"] == ["src/task.py", "src/worker.py"], result
                assert all(s in answer for s in ("Worker", "refresh", "dispatch", "src/task.py", "src/worker.py")), answer
                assert "marker" not in answer, answer

    for prompt in ("Outline ../outside.py and report the first error.",
                   "Use query_validate for this literal Python query and report the error.\n```\n(unknown_node)\n```"):
        with check_case("invalid path" if "outside" in prompt else "invalid query"):
            steps, answer = scenario(cli, workspace, env, config, prompt)
            step, = steps
            if "outside" in prompt:
                assert search_result(step, workspace)["status"] == "invalid"
            else:
                assert step["tool"] == "treemcp_query_validate", step
                args = step["state"]["input"]
                assert args["language"] == "python" and args["query"] == "(unknown_node)", args
                assert not json.loads(step["state"]["output"])["valid"]
            assert answer

    if failures:
        raise AssertionError("Failed OpenCode scenarios: " + ", ".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("--package-root", type=Path,
                        help="Use the integration and fixtures installed in this extracted archive")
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
        shutil.copytree(source / "integrations/opencode-v2", workspace)
        shutil.copytree(source / "tests/fixtures/opencode", workspace, dirs_exist_ok=True)
        (workspace / "modules").mkdir()
        subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
        env = dict(os.environ, TREEMCP_EXECUTABLE=args.server.resolve().as_posix(), OPENCODE_TEST_HOME=str(root / "home"))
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
            parser.error("Bash is required for the shell checks")
        config["providers"] = {"fixture": {
            "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": args.base_url, "apiKey": "local-fixture"},
            "models": {"agent": {"modelID": args.model, "limit": {"context": 32768, "output": 4096}}},
        }}
        config["agents"] = {"build": {"steps": 10}}
        config["model"] = "fixture/agent"
        config["permissions"] = [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "skill", "resource": SKILL, "effect": "allow"},
            {"action": "treemcp_*", "resource": "*", "effect": "allow"},
        ]
        executable = env["TREEMCP_EXECUTABLE"]
        config["permissions"].extend(
            {"action": "shell", "resource": f"{path} --workspace-root {root_arg} search *", "effect": "allow"}
            for path in {shlex.quote(executable), json.dumps(executable, ensure_ascii=False), executable}
            for root_arg in {shlex.quote(workspace.as_posix()), json.dumps(workspace.as_posix(), ensure_ascii=False)})
        exercise(cli, workspace, env, config)


if __name__ == "__main__":
    main()

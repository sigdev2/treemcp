"""Collect private OpenCode sessions for the paired local model check."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from check_opencode import SKILL, prepare_project, search_permissions
from trial_cases import SOURCES, TASKS, trials


def grammar_scenarios(manifest, inventory):
    modes = ("cli", "mcp") if manifest.get("swapped") else ("mcp", "cli")
    for language, index, sources, prompt, _, _ in inventory:
        yield language, modes[index], index, prompt, sources


def inspection_scenarios(manifest):
    if "repository" in manifest:
        from repository_trials import TASKS, cases
    else:
        from inspection_trials import TASKS, cases
    variants = manifest.get("variants")
    if variants is None:
        yield from cases()
        return
    if not isinstance(variants, dict) or not variants or not variants.keys() <= TASKS.keys():
        raise ValueError("Expected known task names")
    for task, mode, variant, prompt, sources in cases():
        if task in variants:
            pair = variants[task]
            if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(q, str) and q.strip() for q in pair):
                raise ValueError(f"Expected two prompts for {task}")
            yield task, mode, variant, prompt.replace(TASKS[task].prompts[variant], pair[variant]), sources


def scenarios(manifest):
    variants = manifest.get("variants")
    if variants is None:
        yield from trials()
        return
    if not isinstance(variants, dict) or not variants or not variants.keys() <= TASKS.keys() or "read" in variants:
        raise ValueError("Expected task names for the follow-up run")
    for task, mode, variant, prompt in trials():
        # Preserve the explicit read instruction and pair it with the same question.
        name = "overview" if task == "read" else task
        if name not in variants:
            continue
        pair = variants[name]
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(q, str) and q.strip() for q in pair):
            raise ValueError(f"Expected a root and nested prompt for {task}")
        yield task, mode, variant, prompt.replace(TASKS[name].prompts[variant], pair[variant])


def populate(root):
    for name, source in SOURCES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(source.encode())
    (root / "modules/src").mkdir(parents=True)
    (root / "modules/src/worker.py").write_bytes(b"def nested_marker(): pass\n")


def session(args, directory, mode, variant, prompt, sources=None):
    workspace = directory / "project"
    package = args.package.resolve()
    server = package / "bin" / ("treemcp.exe" if os.name == "nt" else "treemcp")
    env, config = prepare_project(directory, workspace, package / "share/doc/treemcp",
                                  server, args.base_url.replace("{variant}", str(variant)), args.model)
    populate(workspace)
    for name, source in (sources or {}).items():
        path = workspace / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(source.encode())
    servers = config["mcp"]["servers"]
    if mode == "cli":
        servers.clear()
        if args.routing:
            from routing_trials import CLI_TOOLS
            config["permissions"] = [rule for rule in config["permissions"] if rule["action"] != "shell"]
            config["permissions"].extend(search_permissions(server.as_posix(), workspace, tools=CLI_TOOLS))
    if mode == "mismatch":
        other = directory / "other"
        (other / "src").mkdir(parents=True)
        (other / "src/worker.py").write_bytes(b"def other_marker(): pass\n")
        servers["treemcp"]["command"][-1] = other.as_posix()
    if mode in ("mcp", "denied"):
        config["permissions"] = [rule for rule in config["permissions"] if rule["action"] != "shell"]
    config["permissions"].append({"action": "read", "resource": "*", "effect": "allow"})
    (workspace / "opencode.json").write_text(json.dumps(config), encoding="utf-8")
    skill = (workspace / ".opencode/skills" / SKILL / "SKILL.md").read_text(encoding="utf-8").split("---\n", 2)[2]
    context = (f"\nThe editor project root is {workspace.as_posix()}. The configured TreeMCP executable is "
               f"{server.as_posix()}. The shell is Bash. TreeMCP MCP is {'connected' if servers else 'disabled'}.")
    (workspace / "AGENTS.md").write_text(skill + context, encoding="utf-8")
    start = time.monotonic()
    run = subprocess.run([args.client, "run", "--standalone", "--title", "trial", "--model", "fixture/agent",
                          "--format", "json", prompt], cwd=workspace / "modules" if variant else workspace,
                         env=env, capture_output=True, timeout=420)
    events = [json.loads(line) for line in run.stdout.splitlines()]
    if run.returncode or not events or any(e["type"] == "error" for e in events):
        raise RuntimeError((run.returncode, run.stderr, run.stdout[-2000:]))
    return dict(workspace=str(workspace), server=str(server), prompt=prompt, events=events,
                seconds=round(time.monotonic() - start, 2))


def collect(args):
    args.client = shutil.which(args.client) or args.client
    version = subprocess.check_output([args.client, "--version"], text=True).strip()
    args.output.mkdir(parents=True, exist_ok=False)
    manifest = dict(client=version, model=args.model, package=str(args.package.resolve()),
                    cases=sha256(Path(__file__).with_name("trial_cases.py").read_bytes()).hexdigest())
    if args.routing:
        from routing_trials import cases, fingerprint
        manifest["routing"] = fingerprint()
    elif args.repository:
        manifest["repository"] = sha256(Path(__file__).with_name("repository_trials.py").read_bytes()).hexdigest()
    elif args.inspection:
        manifest["inspection"] = sha256(Path(__file__).with_name("inspection_trials.py").read_bytes()).hexdigest()
    elif args.source:
        from source_trials import cases
        manifest["source"] = sha256(Path(__file__).with_name("source_trials.py").read_bytes()).hexdigest()
    elif args.impact:
        from impact_trials import cases
        manifest["impact"] = sha256(Path(__file__).with_name("impact_trials.py").read_bytes()).hexdigest()
    elif args.grammars or args.swap_grammars:
        from grammar_trials import cases
        manifest["grammars"] = sha256(Path(__file__).with_name("grammar_trials.py").read_bytes()).hexdigest()
        if args.swap_grammars:
            manifest["swapped"] = True
    if args.variants:
        manifest["variants"] = json.loads(args.variants.read_bytes())
    if args.settings:
        manifest["settings"] = sha256(args.settings.read_bytes()).hexdigest()
    (args.output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if "inspection" in manifest or "repository" in manifest:
        runs = inspection_scenarios(manifest)
    elif "impact" in manifest or "source" in manifest or "routing" in manifest:
        runs = cases()
    elif "grammars" in manifest:
        runs = grammar_scenarios(manifest, cases())
    else:
        runs = ((*trial, None) for trial in scenarios(manifest))
    for task, mode, variant, prompt, sources in runs:
        key = f"{task}-{mode}-{variant}"
        with tempfile.TemporaryDirectory() as temp:
            record = session(args, Path(temp), mode, variant, prompt, sources)
        (args.output / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")
        calls = [e["part"]["tool"] for e in record["events"] if e["type"] == "tool_use"]
        print(key, record["seconds"], calls, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--client", default="opencode")
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", required=True, help="Local endpoint, optionally with a {variant} seed selector")
    parser.add_argument("--settings", type=Path, help="Private model and seed settings file to fingerprint")
    runs = parser.add_mutually_exclusive_group()
    runs.add_argument("--routing", action="store_true", help="Run mixed tool selection and batching questions")
    runs.add_argument("--repository", action="store_true", help="Run stage 15 repository and module questions")
    runs.add_argument("--inspection", action="store_true", help="Run stage 14 declaration and analysis questions")
    runs.add_argument("--source", action="store_true", help="Run the stage 13 declaration and read questions")
    runs.add_argument("--impact", action="store_true", help="Run the stage 12 call and impact questions")
    parser.add_argument("--variants", type=Path, help="Follow-up JSON mapping selected tasks to two fresh prompts")
    runs.add_argument("--grammars", action="store_true", help="Run stage 11 language tasks instead of shared controls")
    runs.add_argument("--swap-grammars", action="store_true", help="Use the other wording and directory for each transport")
    options = parser.parse_args()
    if options.variants and (options.routing or options.source or options.impact or options.grammars or options.swap_grammars):
        parser.error("--variants supports shared, inspection and repository tasks only")
    collect(options)

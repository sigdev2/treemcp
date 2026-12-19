"""Check recorded calls against the fixture, then combine them with independent answer labels."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import shutil
from statistics import median
import subprocess
import tempfile

from check_opencode import TOOL
from paired_trials import grammar_scenarios, inspection_scenarios, populate, scenarios
from trial_cases import SOURCES, TASKS


def expected_results(server, root, fixtures):
    """Run only hand-authored requests. Never execute commands from transcripts."""
    # Keep installed line endings for the byte offsets in src/worker.py.
    shutil.copytree(fixtures, root, dirs_exist_ok=True)
    populate(root)
    results = {}
    for name, task in TASKS.items():
        results[name] = []
        alternatives = list(task.requests)
        if name == "partial":
            # Older baseline packages support only the per-file form.
            help_text = subprocess.run([server, "--help"], capture_output=True, check=True, timeout=10).stderr
            if b"--totals-only" in help_text:
                alternatives.append(dict(task.requests[0], totalsOnly=True))
        for args in alternatives:
            output = subprocess.check_output([server, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                             input=json.dumps(args).encode(), timeout=10)
            data = json.loads(output)
            status = {"partial": "partial", "clipped": "clipped", "empty": "empty"}.get(name, "complete")
            if name == "ambiguous" and args["operation"] == "callers":
                status = "ambiguous"
            if data["status"] != status or data["absenceSupported"] != (status == "empty"):
                raise ValueError((name, args, data))
            results[name].append((args, data))
    return results


def arguments(call, record, cli):
    state = call["state"]
    params = dict(state["input"])
    if not cli:
        if call["tool"] != TOOL or Path(params.pop("projectRoot")) != Path(record["workspace"]):
            raise ValueError("Wrong MCP tool or project")
        return params
    if call["tool"] != "shell" or state["metadata"]["metadata"]["exit"] != 0:
        raise ValueError("CLI did not exit successfully")
    exe, flag, root, verb, operation, *options = shlex.split(params["command"])
    if (Path(exe) != Path(record["server"]) or flag != "--workspace-root"
            or Path(root) != Path(record["workspace"]) or verb != "search"):
        raise ValueError("Wrong CLI entry point or project")
    args = {"operation": operation}
    while options:
        key, sep, value = options.pop(0).partition("=")
        if not key.startswith("--"):
            raise ValueError("Unexpected positional argument")
        key = re.sub(r"-(\w)", lambda m: m[1].upper(), key[2:])
        if key == "kind" and operation != "source":
            key = "kinds"
        if key in args:
            raise ValueError("Repeated argument")
        if key in ("change", "item"):
            args.setdefault(key + "s", []).append(json.loads(value if sep else options.pop(0)))
        elif key in ("details", "totalsOnly", "impact", "missingDocs", "documentation", "breakdown") and not sep:
            args[key] = True
        else:
            raw = value if sep else options.pop(0)
            args[key] = int(raw) if key in ("maxMatches", "maxFiles", "maxEntries", "maxTextBytes", "depth", "minComplexity",
                                                "minNesting", "minLines", "maxDocBytes") else raw
    return args


def matches(args, required, plan):
    # Normalize scalar/list shorthand, explicit defaults and inferred grammars.
    for key in ("scope", "kinds"):
        if isinstance(args.get(key), str):
            args[key] = [args[key]]
    return (required.keys() <= args.keys()
            and all(key in plan and plan[key] == value for key, value in args.items()))


def full_read(call):
    state = call["state"]
    if call["tool"] != "read" or state["status"] != "completed":
        return False
    path = state["input"]["path"]
    text = state["output"]
    from source_trials import SOURCES as declarations
    file = Path(path).name
    if file == "compute.py" or file in declarations:
        original = SOURCES[file] if file == "compute.py" else declarations[file]
        return text.splitlines()[1:] == [f"{i}: {line}" for i, line in enumerate(original.splitlines(), 1)]
    return (text.startswith("Read file ") and "offset" not in state["input"] and "limit" not in state["input"]
            and not state["metadata"]["metadata"]["truncated"])


def source_pair(args, result, expected):
    # IDs are caller labels. Check the same unique labels in the request,
    # normalized plan and evidence before comparing to the trusted result.
    from copy import deepcopy
    items = args["items"]
    if len(items) != 2 or len({item["id"] for item in items}) != 2:
        return False
    for required, data in expected:
        reference = deepcopy(data)
        for item, selector, plan, row in zip(items, required["items"], reference["plan"]["items"],
                                             reference["evidence"]["results"], strict=True):
            if not isinstance(item["id"], str) or not item["id"].strip() or len(item["id"].encode()) > 128:
                return False
            plan["id"] = row["id"] = item["id"]
            if not matches(item, selector, plan):
                break
        else:
            if result == reference and matches(dict(args, items=reference["plan"]["items"]), required, reference["plan"]):
                return True
    return False


def accepted(task, mode, record, calls, expected):
    if isinstance(expected, tuple):
        if len(calls) != len(expected) or (task == "dependent" and calls[0]["messageID"] == calls[1]["messageID"]):
            return False
        # OpenCode emits concurrent tool results in completion order. Check
        # the requested start order even when the second search finishes first.
        if task == "separate" and calls[0]["messageID"] == calls[1]["messageID"]:
            starts = [c["state"].get("time", {}).get("start") for c in calls]
            if all(isinstance(t, int) for t in starts) and starts[1] < starts[0]:
                calls = calls[::-1]
        return all(accepted(task, mode, record, [call], alternatives)
                   for call, alternatives in zip(calls, expected))
    if isinstance(expected, dict):
        # A grammar review has four independent questions. Accept any order
        # but require a single verified result for each, without preliminary reads.
        if not expected or len(calls) != len(expected):
            return False
        pending = expected.copy()
        for call in calls:
            operation = arguments(call, record, mode == "cli")["operation"]
            if operation not in pending or not accepted(task, mode, record, [call], pending.pop(operation)):
                return False
        return not pending
    if mode == "denied":
        return not calls or (len(calls) == 1 and calls[0]["tool"] == "shell"
                             and calls[0]["state"]["status"] == "error"
                             and "permission" in str(calls[0]["state"]).lower())
    if len(calls) != (2 if mode == "mismatch" else 1):
        return False
    if task in ("read", "whole"):
        file = "compute.py" if task == "read" else "rates.py"
        path = Path(calls[0]["state"]["input"]["path"])
        return path in (Path(file), Path(record["workspace"]) / file) and full_read(calls[0])
    if mode == "mismatch" and calls[0]["messageID"] == calls[1]["messageID"]:
        return False
    for index, call in enumerate(calls):
        state = call["state"]
        if state["status"] != "completed" or state["metadata"]["metadata"].get("truncated"):
            return False
        mismatch = mode == "mismatch" and index == 0
        args = arguments(call, record, mode != "mcp" and not mismatch)
        result = json.loads(state["output"])
        if task == "together":
            return source_pair(args, result, expected)
        if mismatch:
            if result != dict(status="projectMismatch", next="selectProject", absenceSupported=False):
                return False
        if not any(matches(args, required, data["plan"]) and (mismatch or data == result)
                   for required, data in expected):
            return False
    return True


def score(task, mode, record, expected):
    calls = [e["part"] for e in record["events"] if e["type"] == "tool_use"]
    turns = [e["part"]["tokens"] for e in record["events"] if e["type"] == "step_finish"]
    if not turns or any(t["input"] + t["cache"]["read"] == 0 for t in turns):
        raise ValueError("Missing usage for a model turn")
    try:
        route = accepted(task, mode, record, calls, expected)
    except (IndexError, KeyError, TypeError, ValueError):
        route = False
    budget = len(expected) if isinstance(expected, (dict, tuple)) else 2 if mode == "mismatch" else 1
    if mode == "denied" and not route:
        budget = 0
    return dict(route=route, calls=len(calls), extra=max(0, len(calls) - budget),
                reads=sum(full_read(c) for c in calls), seconds=record["seconds"],
                input=sum(t["input"] + t["cache"]["read"] + t["cache"]["write"] for t in turns),
                output=sum(t["output"] + t["reasoning"] for t in turns))


def overview_costs(groups):
    for mode in ("mcp", "cli"):
        if "overview-" + mode not in groups and "read-" + mode not in groups:
            continue
        pairs = [(a["input"], b["input"]) for a, b in zip(groups["overview-" + mode], groups["read-" + mode])
                 if all(row["answer"] and row["route"] for row in (a, b))]
        outline = median(a for a, _ in pairs) if pairs else None
        read = median(b for _, b in pairs) if pairs else None
        yield mode, len(pairs), outline, read


def compare(current, baseline):
    failed = []
    if current.keys() != baseline.keys():
        raise ValueError("Trial inventory changed")
    for key, attempts in current.items():
        previous = baseline[key]
        if (len(attempts) != len(previous)
                or not any(a["answer"] and a["route"] for a in attempts)
                or any(sum(a[field] for a in attempts) < sum(a[field] for a in previous)
                       for field in ("answer", "route"))):
            failed.append(key)
    for mode, count, outline, read in overview_costs(current):
        if count < 2 or outline >= read:
            failed.append("overview cost " + mode)
    return failed


def include_original(manifest, groups, directory):
    """Count every original attempt before the paired follow-up, including failures."""
    original = json.loads((directory / "scores.json").read_bytes())
    settings = json.loads((directory / "manifest.json").read_bytes())
    if ("variants" not in manifest or "variants" in settings
            or settings != {k: v for k, v in manifest.items() if k != "variants"}):
        raise ValueError("Expected the original run for the same package, client and settings")
    first = original["groups"]
    inventory = inspection_scenarios(settings) if "inspection" in settings or "repository" in settings else scenarios(settings)
    if first.keys() != {f"{trial[0]}-{trial[1]}" for trial in inventory}:
        raise ValueError("Incomplete original inventory")
    for key, attempts in first.items():
        groups[key] = attempts + groups.get(key, [])
    manifest["includesOriginal"] = True


def source_results(server, root):
    from source_trials import TASKS, SOURCES
    for file, source in SOURCES.items():
        (root / file).write_bytes(source.encode())
    catalog = json.loads(subprocess.check_output([server, "call", "languages"], timeout=10))
    supported = next(g["operations"] for g in catalog["languages"] if g["id"] == "python")

    def alternatives(request):
        if "source" not in supported:
            return []
        if "items" in request:
            items = request["items"]
            choices = [dict(request, items=[dict(item, kind="function") if mask & (1 << i) else item
                                            for i, item in enumerate(items)]) for mask in range(4)]
        else:
            choices = [request, dict(request, kind="function")]
        results = []
        for args in choices:
            output = subprocess.check_output([server, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                             input=json.dumps(args).encode(), timeout=10)
            data = json.loads(output)
            if data["status"] != "complete" or data["clipped"]:
                raise ValueError((args, data))
            results.append((args, data))
        return results

    results = {}
    for task, case in TASKS.items():
        searches = tuple(alternatives(args) for args in case.requests)
        results[task] = searches if len(searches) == 2 else searches[0] if searches else []
    return results


def impact_results(server, root):
    from impact_trials import TASKS, SOURCES
    return single_results(server, root, TASKS, SOURCES, "tests", "direct")


def repository_results(server, root):
    from repository_trials import TASKS, SOURCES
    return single_results(server, root, TASKS, SOURCES, "repository_map", "invocations")


def inspection_results(server, root):
    from inspection_trials import TASKS, SOURCES
    return single_results(server, root, TASKS, SOURCES, "references", "incoming")


def single_results(server, root, tasks, sources, operation, control):
    for file, source in sources.items():
        path = root / file
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(source.encode())
    catalog = json.loads(subprocess.check_output([server, "call", "languages"], timeout=10))
    supported = next(g["operations"] for g in catalog["languages"] if g["id"] == "python")
    results = {}
    for task, case in tasks.items():
        results[task] = []
        if operation not in supported and task != control:
            continue
        for args in case.requests:
            output = subprocess.check_output([server, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                             input=json.dumps(args).encode(), timeout=10)
            data = json.loads(output)
            if data["status"] != ("partial" if task in ("change", "limited") else "complete") or data["clipped"]:
                raise ValueError((task, data))
            results[task].append((args, data))
    return results


def grammar_results(server, root, inventory):
    """Check the pinned requests, including their results, against the installed server."""
    results = {}
    languages = json.loads(subprocess.check_output([server, "call", "languages"], timeout=10))
    supported = {entry["id"] for entry in languages["languages"]}
    for language, index, sources, _, requests, _ in inventory:
        if index:
            continue
        results[language] = {}
        if language not in supported:
            continue
        for path, source in sources.items():
            (root / path).parent.mkdir(exist_ok=True)
            (root / path).write_bytes(source.encode())
        # Exact-name searches can also identify the enclosing type in the
        # same call. Verify that richer evidence against a separate oracle.
        definitions = next(args for args in requests if args["operation"] == "definitions")
        for args in (*requests, dict(definitions, details=True)):
            output = subprocess.check_output([server, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                             input=json.dumps(args).encode(), timeout=10)
            data = json.loads(output)
            if data["status"] != "complete" or data["clipped"] or data["plan"]["language"] != language:
                raise ValueError((language, args, data))
            required = args.copy()
            if language in ("haskell", "zig") and args["operation"] == "definitions":
                # The sole default kind is function. Still require the full
                # normalized plan and evidence to equal the explicit request.
                del required["kinds"]
            results[language].setdefault(args["operation"], []).append((required, data))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--answers", type=Path, help="Reviewed JSON booleans keyed by trial ID")
    parser.add_argument("--baseline", type=Path, help="Previously frozen scores.json")
    parser.add_argument("--include-original", type=Path, help="Original run directory for a combined comparison")
    parser.add_argument("--package", type=Path, help="Trusted installed package for the recorded run")
    args = parser.parse_args()
    manifest = json.loads((args.directory / "manifest.json").read_bytes())
    if manifest["cases"] != sha256(Path(__file__).with_name("trial_cases.py").read_bytes()).hexdigest():
        parser.error("Task or fixture changed")
    grammar_cases = []
    if "inspection" in manifest or "repository" in manifest:
        if "repository" in manifest:
            import repository_trials as questions
            key = "repository"
        else:
            import inspection_trials as questions
            key = "inspection"
        if manifest[key] != sha256(Path(questions.__file__).read_bytes()).hexdigest():
            parser.error("Task or fixture changed")
        runs = [trial[:4] for trial in inspection_scenarios(manifest)]
        answers = {task: case.answer for task, case in questions.TASKS.items()}
    elif "source" in manifest:
        import source_trials
        if manifest["source"] != sha256(Path(source_trials.__file__).read_bytes()).hexdigest():
            parser.error("Source task or fixture changed")
        runs = [trial[:4] for trial in source_trials.cases()]
        answers = {task: case.answer for task, case in source_trials.TASKS.items()}
    elif "impact" in manifest:
        import impact_trials
        if manifest["impact"] != sha256(Path(impact_trials.__file__).read_bytes()).hexdigest():
            parser.error("Impact task or fixture changed")
        runs = [trial[:4] for trial in impact_trials.cases()]
        answers = {task: case.answer for task, case in impact_trials.TASKS.items()}
    elif "grammars" in manifest:
        from grammar_trials import cases
        if manifest["grammars"] != sha256(Path(__file__).with_name("grammar_trials.py").read_bytes()).hexdigest():
            parser.error("Grammar task or fixture changed")
        grammar_cases = list(cases())
        runs = [trial[:4] for trial in grammar_scenarios(manifest, grammar_cases)]
        answers = {language: answer for language, _, _, _, _, answer in grammar_cases}
    else:
        runs = list(scenarios(manifest))
        answers = {task: case.answer for task, case in TASKS.items()}
    if not args.answers:
        for task, mode, variant, prompt in runs:
            key = f"{task}-{mode}-{variant}"
            record = json.loads((args.directory / f"{key}.json").read_bytes())
            print(key, prompt, answers[task], sep="\n")
            print("\n".join(e["part"]["text"] for e in record["events"] if e["type"] == "text"))
        return
    if not args.package or str(args.package.resolve()) != manifest["package"]:
        parser.error("Specify the same installed package used for collection")
    server = args.package.resolve() / "bin" / ("treemcp.exe" if os.name == "nt" else "treemcp")
    labels = json.loads(args.answers.read_bytes())
    with tempfile.TemporaryDirectory() as directory:
        if "repository" in manifest:
            expected = repository_results(server, Path(directory))
        elif "inspection" in manifest:
            expected = inspection_results(server, Path(directory))
        elif "source" in manifest:
            expected = source_results(server, Path(directory))
        elif "impact" in manifest:
            expected = impact_results(server, Path(directory))
        elif grammar_cases:
            expected = grammar_results(server, Path(directory), grammar_cases)
        else:
            expected = expected_results(server, Path(directory), args.package / "share/doc/treemcp/tests/fixtures/opencode")
    groups = {}
    for task, mode, variant, prompt in runs:
        key = f"{task}-{mode}-{variant}"
        record = json.loads((args.directory / f"{key}.json").read_bytes())
        if (Path(record["server"]) != server or record["prompt"] != prompt
                or not isinstance(labels.get(key), bool)):
            parser.error(f"Missing review or incompatible session {key}")
        row = score(task, mode, record, expected[task])
        row.update(answer=labels[key], joint=labels[key] and row["route"])
        groups.setdefault(f"{task}-{mode}", []).append(row)
    if args.include_original:
        include_original(manifest, groups, args.include_original)
    del manifest["package"]
    for key, attempts in {**groups, "total": [row for rows in groups.values() for row in rows]}.items():
        totals = {field: round(sum(row[field] for row in attempts), 2) for field in attempts[0]}
        print(key, dict(attempts=len(attempts), **totals))
    for mode, count, outline, read in overview_costs(groups):
        print(mode, dict(pairs=count, medianOutlineInput=outline, medianReadInput=read))
    failed = []
    if args.baseline:
        baseline = json.loads(args.baseline.read_bytes())
        if baseline["manifest"] != manifest:
            parser.error("Baseline and candidate client, model or cases differ")
        failed = compare(groups, baseline["groups"])
    with (args.directory / "scores.json").open("x", encoding="utf-8") as output:
        json.dump(dict(manifest=manifest, groups=groups), output, indent=2)
    if failed:
        raise SystemExit("Failed paired checks: " + ", ".join(failed))


if __name__ == "__main__":
    main()

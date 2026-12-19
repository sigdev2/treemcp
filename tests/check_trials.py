"""Exercise the trial fixtures and scoring gates without OpenCode or a model."""

from copy import deepcopy
import json
from pathlib import Path
import shlex
import sys
import tempfile

from check_workspace import checked_project, wire_session
from paired_trials import grammar_scenarios, inspection_scenarios, scenarios
from score_trials import (accepted, compare, expected_results, grammar_results, impact_results, include_original, inspection_results,
                          overview_costs, repository_results, routing_results, routing_subsets, score, source_results)
from routing_trials import cases as routing_cases
from trial_cases import SOURCES, TASKS, trials
from grammar_trials import LANGUAGES, cases


def check(binary, root):
    expected = expected_results(binary, root, Path(__file__).parent / "fixtures/opencode")
    grammars = grammar_results(binary, root, cases())
    impact = impact_results(binary, root)
    repositories = repository_results(binary, root)
    inventory = repositories["onboard"][0][1]["evidence"]["inventory"]
    assert inventory["files"] == 5 and inventory["declarations"] == 4
    assert [(r["language"], r["files"]) for r in inventory["languages"]] == [("python", 1), ("typescript", 4)]
    entry, = inventory["entryPoints"]
    assert entry["inferred"] and entry["path"] == "kit/main.ts" and entry["range"]["startRow"] == 1
    top = inventory["frequentlyReferenced"][0]
    assert top["path"] == "kit/core.ts" and top["importers"] == 2
    limited = repositories["limited"][0][1]
    assert not limited["absenceSupported"] and limited["scanned"]["files"] == ["kit/auxiliary.py"]
    for _, data in repositories["chain"]:
        trace = data["evidence"]
        assert trace["pathFound"] and trace["edgePath"] == [0, 1]
        assert [(e["kind"], e["destination"]) for e in trace["imports"]] == [
            ("import", "kit/relay.ts"), ("reexport", "kit/core.ts")]
    for _, data in repositories["importers"]:
        assert [(e["source"], e["range"]["startRow"]) for e in data["evidence"]["imports"]] == [
            ("kit/relay.ts", 0), ("kit/ui.ts", 0)]
    calls = repositories["invocations"][0][1]["evidence"]
    edge, = calls["edges"]
    assert calls["nodes"][edge["caller"]]["qualifiedName"] == "draw" and edge["range"]["startRow"] == 1
    inspections = inspection_results(binary, root)
    for _, data in inspections["filtered"]:
        hit, = data["evidence"]["items"][0]["matches"]
        assert hit["qualifiedName"] == "Cold.get_key" and hit["range"]["startRow"] == 4
    refs = inspections["occurrences"][0][1]["evidence"]["references"]
    assert [(hit["range"]["startRow"], hit["role"]) for hit in refs] == [(0, "definition"), (5, "call"), (7, "value")]
    edge, = inspections["incoming"][0][1]["evidence"]["edges"]
    assert edge["range"]["startRow"] == 5
    fn, = inspections["complex"][0][1]["evidence"]["functions"]
    assert fn["qualifiedName"] == "choose" and fn["range"]["startRow"] == 11 and fn["complexity"] == 3
    assert fn["breakdown"] == dict(base=1, decisions=dict(for_statement=1, if_statement=1))
    for _, data in inspections["undocumented"]:
        evidence = data["evidence"]
        rows = evidence["entries"] if "entries" in evidence else evidence["items"][0]["matches"]
        assert [(row["name"], row["range"]["startRow"]) for row in rows] == [("bill", 4), ("choose", 11)]
    source = source_results(binary, root)
    net = "def net(n):\n    return rebate(n) + 7"
    assert source["known"][0][1]["evidence"]["source"]["text"] == net
    for _, data in source["together"]:
        rows = data["evidence"]["results"]
        assert [row["source"]["text"] for row in rows] == [net, "def tax(n):\n    return 3 * n"]
        assert [row["source"]["declarationRange"]["startRow"] for row in rows] == [0, 0]
    helper = source["dependent"][1][0][1]["evidence"]["source"]
    assert helper["text"] == "def rebate(n):\n    return n // 4" and helper["declarationRange"]["startRow"] == 3
    direct = impact["direct"][0][1]["evidence"]
    assert "impact" not in direct
    related = impact["related"][0][1]["evidence"]
    assert direct["edges"] == related["edges"][:2]
    assert [(e["caller"], e["callee"], e["range"]["startRow"]) for e in related["edges"]] == [
        (1, 0, 1), (2, 0, 3), (3, 1, 2)]
    assert [n["qualifiedName"] for n in related["nodes"]] == ["charge", "submit", "test_cash", "test_cart"]
    assert [(t["reason"], t["edgePath"]) for t in related["tests"]] == [("direct", [1]), ("helper", [2, 0])]
    for _, change in impact["change"]:
        assert change["limitsReached"] == ["maxFiles"] and not change["absenceSupported"]
        assert change["evidence"]["affectedFiles"] == ["billing/api.py", "billing/bridge.py"]
        assert [i["edgePath"] for i in change["evidence"]["impact"]] == [[], [0]]
    with wire_session(binary, root, cwd=root / "modules") as (_, _, request):
        for alternatives in (*expected.values(), *repositories.values(), *impact.values(), *inspections.values(), *source["dependent"], source["together"],
                             source["separate"][1]):
            for args, result in alternatives:
                call = dict(name="symbol_search", arguments=dict(args, projectRoot=str(root)))
                assert request("tools/call", call)["structuredContent"] == result
        for language, variant, _, _, requests, _ in cases():
            if variant:
                continue
            results = []
            calls = []
            for args in requests:
                call = dict(name="symbol_search", arguments=dict(args, projectRoot=str(root)))
                data = request("tools/call", call)["structuredContent"]
                assert data["status"] == "complete" and not data["clipped"], data
                assert data["plan"]["language"] == language
                results.append(data["evidence"])
                calls.append(dict(tool="treemcp_symbol_search", state=dict(status="completed", input=call["arguments"],
                                  metadata={"metadata": {"truncated": False}}, output=json.dumps(data))))
            record = dict(workspace=str(root))
            assert accepted(language, "mcp", record, calls[::-1], grammars[language])
            assert not accepted(language, "mcp", record, calls[:-1], grammars[language])
            with_owner = deepcopy(calls)
            lookup = with_owner[0]["state"]
            lookup["input"]["details"] = True
            assert not accepted(language, "mcp", record, with_owner, grammars[language])
            richer = request("tools/call", dict(name="symbol_search", arguments=lookup["input"]))["structuredContent"]
            lookup["output"] = json.dumps(richer)
            assert accepted(language, "mcp", record, with_owner, grammars[language])
            assert not accepted(language, "mcp", record, [*calls, calls[0]], grammars[language])
            del lookup["input"]["kinds"]
            implicit = request("tools/call", dict(name="symbol_search", arguments=lookup["input"]))["structuredContent"]
            lookup["output"] = json.dumps(implicit)
            assert (implicit == richer) == (language in ("haskell", "zig"))
            assert accepted(language, "mcp", record, with_owner, grammars[language]) == (implicit == richer)
            names, api, flow, counts = results
            ext, _, leaf, run, row = LANGUAGES[language]
            hit, = names["items"][0]["matches"]
            assert (hit["path"], hit["name"], hit["range"]["startRow"]) == (f"catalog/demo.{ext}", "leaf", row)
            assert [(f["signature"], f["range"]["startRow"]) for f in api["entries"]
                    if f["kind"] == "function"] == [(leaf, row), (run, row+1)]
            edge, = flow["edges"]
            assert not flow["unresolved"] and not flow["ambiguous"]
            assert (edge["caller"], edge["callee"], edge["range"]["startRow"]) == (1, 0, row+1)
            assert [n["qualifiedName"].split(".")[-1] for n in flow["nodes"]] == ["leaf", "run"]
            assert [(f["range"]["startRow"], f["complexity"]) for f in counts["functions"]] == [(row, 1), (row+1, 1)]
    partial = expected["partial"][0][1]
    assert partial["scanned"]["files"] == ["review/check.py"] and not partial["clipped"]
    totals = partial["evidence"]["totals"]
    assert [totals[k] for k in ("totalLines", "codeLines", "commentLines", "blankLines")] == [9, 7, 1, 1]
    names, outline = [data["evidence"] for _, data in expected["clipped"]]
    for entry in (names["items"][0]["matches"][0], outline["entries"][0]):
        assert entry["name"] == "clean" and entry["range"]["startRow"] == 1
    assert [(c["qualifiedName"], c["startRow"]) for c in expected["ambiguous"][0][1]["candidates"]] == [
        ("Gauge::seal", 1), ("Vault::seal", 5)]
    function, = expected["overview"][0][1]["evidence"]["entries"]
    assert function["signature"] == "def scramble(x: int) -> int:" and function["range"]["startRow"] == 0
    assert len(SOURCES["compute.py"].splitlines()) == 292
    hit, = expected["root"][0][1]["evidence"]["items"][0]["matches"]
    assert hit["name"] == "refresh" and hit["range"]["startRow"] == 1

    tokens = dict(input=10, output=4, reasoning=5, cache=dict(read=6, write=7))
    state = dict(status="completed", metadata={"metadata": {"truncated": False}})
    for name in ("dependent", "separate", "together"):
        calls = []
        record = dict(workspace=str(root), server=str(binary))
        steps = source[name] if name != "together" else (source[name],)
        for index, alternatives in enumerate(steps):
            args, data = alternatives[0]
            calls.append(dict(tool="treemcp_symbol_search", messageID=index, state=dict(
                state, input=dict(args, projectRoot=str(root)), output=json.dumps(data))))
        assert accepted(name, "mcp", record, calls, source[name])
        assert not accepted(name, "mcp", record, calls + calls, source[name])
        if name == "dependent":
            calls[1]["messageID"] = 0
            assert not accepted(name, "mcp", record, calls, source[name])
        if name == "separate":
            calls[1]["messageID"] = 0
            calls[0]["state"]["time"] = dict(start=1, end=5)
            calls[1]["state"]["time"] = dict(start=2, end=4)
            assert accepted(name, "mcp", record, calls[::-1], source[name])
            calls[1]["state"]["time"]["start"] = 0
            assert not accepted(name, "mcp", record, calls, source[name])
        if name == "together":
            cli = shlex.join([binary.as_posix(), "--workspace-root", root.as_posix(), "search", "source",
                              "--item", json.dumps(args["items"][0]), "--item", json.dumps(args["items"][1])])
            step = dict(tool="shell", state=dict(state, input=dict(command=cli), output=json.dumps(data),
                        metadata={"metadata": {"exit": 0, "truncated": False}}))
            assert accepted(name, "cli", record, [step], source[name])
            wrong = deepcopy(data)
            wrong["evidence"]["results"].reverse()
            step["state"]["output"] = json.dumps(wrong)
            assert not accepted(name, "cli", record, [step], source[name])
    command = shlex.join([binary.as_posix(), "--workspace-root", root.as_posix(), "search", "metrics",
                          "--language", "python", "--scope", "review", "--max-files", "1"])
    shell = dict(tool="shell", messageID=2, state=dict(state, input=dict(command=command), output=json.dumps(partial),
                 metadata={"metadata": {"exit": 0, "truncated": False}}))
    mcp = dict(tool="treemcp_symbol_search", messageID=1, state=dict(state, output=json.dumps(partial),
               input=dict(TASKS["partial"].requests[0], projectRoot=str(root))))

    def evaluate(mode, *calls):
        events = [dict(type="tool_use", part=call) for call in calls]
        events += [dict(type="step_finish", part=dict(tokens=tokens))] * 2
        record = dict(workspace=str(root), server=str(binary), seconds=1.5, events=events)
        return score("partial", mode, record, expected["partial"])

    assert evaluate("mcp", mcp) == dict(route=True, calls=1, extra=0, reads=0, seconds=1.5, input=46, output=18)
    assert evaluate("cli", shell)["route"] and not evaluate("cli", mcp)["route"]
    assert evaluate("explicit", shell)["route"] and not evaluate("explicit", mcp)["route"]
    assert evaluate("denied")["route"] and not evaluate("denied", mcp)["route"]
    assert not evaluate("mcp", mcp, mcp)["route"] and evaluate("mcp", mcp, mcp)["extra"] == 1
    compact_args, compact = expected["partial"][1]
    assert compact["evidence"] == {"totals": partial["evidence"]["totals"]}
    for mode, step in (("mcp", mcp), ("cli", shell)):
        compact_call = deepcopy(step)
        compact_call["state"]["output"] = json.dumps(compact)
        if mode == "cli":
            compact_call["state"]["input"]["command"] += " --totals-only"
        else:
            compact_call["state"]["input"] = dict(compact_args, projectRoot=str(root))
        assert evaluate(mode, compact_call)["route"]
        compact_call["state"]["output"] = json.dumps(partial)
        assert not evaluate(mode, compact_call)["route"]
    bad = deepcopy(shell)
    bad["state"]["metadata"]["metadata"]["exit"] = 1
    assert not evaluate("cli", bad)["route"]
    bad = deepcopy(mcp)
    bad["state"]["input"]["scope"] = "."
    assert not evaluate("mcp", bad)["route"]
    bad = deepcopy(mcp)
    bad["state"]["input"]["projectRoot"] = str(root / "modules")
    assert not evaluate("mcp", bad)["route"]
    bad = deepcopy(mcp)
    bad["state"]["output"] = json.dumps(dict(partial, absenceSupported=True))
    assert not evaluate("mcp", bad)["route"]
    bad = deepcopy(shell)
    bad["state"]["metadata"]["metadata"]["truncated"] = True
    assert not evaluate("cli", bad)["route"]
    assert not evaluate("mismatch", mcp, shell)["route"]
    mcp["state"]["output"] = json.dumps(dict(status="projectMismatch", next="selectProject", absenceSupported=False))
    assert evaluate("mismatch", mcp, shell)["route"]
    shell["messageID"] = 1
    assert not evaluate("mismatch", mcp, shell)["route"]

    lines = [f"{row}: {line}" for row, line in enumerate(SOURCES["compute.py"].splitlines(), 1)]
    read = dict(tool="read", state=dict(state, input={"path": str(root / "compute.py")},
                output="Read file compute.py\n" + "\n".join(lines)))
    record = dict(workspace=str(root), seconds=1.5, events=[
        dict(type="tool_use", part=read), dict(type="step_finish", part=dict(tokens=tokens))])
    control = score("read", "cli", record, [])
    assert control["reads"] == 1 and control["route"]
    read["state"]["output"] = read["state"]["output"].rsplit("\n", 1)[0]
    control = score("read", "cli", record, [])
    assert control["reads"] == 0 and not control["route"]


def check_routing(binary, root):
    inventory = list(routing_cases())
    expected = routing_results(binary, root, Path(__file__).parent / "fixtures/opencode")
    assert len(inventory) == 2 * len(expected) == 40
    assert {(task, mode) for task, mode, *_ in inventory} == {
        (task, mode) for task in expected for mode in ("cli", "mcp")}
    subsets = routing_subsets({f"{task}-{mode}": [task] for task, mode, *_ in inventory})
    assert subsets["mcp"] == subsets["cli"] == list(expected)
    assert subsets["grouped"] == [task for task in list(expected)[:8] for _ in range(2)]
    assert expected["totals"][0][1]["evidence"]["totals"]["codeLines"] == 5
    assert expected["position"][0][1]["evidence"]["node"]["text"] == "scale"
    assert [item["status"] for item in expected["stale"][0][1]["evidence"]["results"]] == ["complete", "stale"]
    graph = expected["changes"][0][1]["evidence"]
    assert [(graph["nodes"][item["node"]]["qualifiedName"], item["hops"]) for item in graph["impact"]] == [
        ("charge", 0), ("ship", 0), ("submit", 1), ("test_cash", 1), ("test_cart", 2)]
    assert [(graph["nodes"][edge["caller"]]["qualifiedName"], edge["spelling"],
             graph["nodes"][edge["callee"]]["qualifiedName"]) for edge in graph["edges"]] == [
        ("submit", "pay", "charge"), ("test_cash", "charge", "charge"), ("test_cart", "submit", "submit")]
    assert expected["patterns"][0][1]["stats"]["treeBuilds"] == 2
    valid, failed = expected["broken"][0][1]["items"]
    assert [match["captures"][0]["text"] for match in valid["matches"]] == ["2", "5"]
    assert failed["incomplete"] and failed["error"]["byteOffset"] == 1
    assert expected["validation"][0][1]["diagnostic"] == failed["error"]
    assert [n["type"] for n in expected["tree"][0][1]["nodes"] if n["named"]] == [
        "module", "expression_statement", "assignment"]

    record = dict(workspace=str(root), server=str(binary))

    def event(tool, args, result, turn=1):
        return dict(tool=tool, messageID=turn, state=dict(status="completed", input=args, output=json.dumps(result),
                    metadata={"metadata": {"exit": 0, "truncated": False}}))

    with wire_session(binary, root) as (_, _, request):
        workspace = checked_project(request, root)
        check = event("treemcp_check_workspace", dict(projectRoot=str(root)), dict(matches=True, workspaceId=workspace), 0)

        def replay(options, turn=1):
            args, result = options[0]
            payload = args.copy()
            name = payload.pop("tool", "symbol_search")
            calls = []
            if name == "symbol_search":
                payload["projectRoot"] = str(root)
            elif "paths" in payload:
                payload["workspaceId"] = workspace
                calls.append(check)
            reply = request("tools/call", dict(name=name, arguments=payload))
            assert reply["structuredContent"] == result, (payload, reply)
            return calls + [event("treemcp_" + name, payload, result, turn)]

        for task, options in expected.items():
            if task == "follow":
                calls = replay(options[0]) + replay(options[1], 2)
                assert not accepted(task, "mcp", record, replay(options[0]) + replay(options[1]), options)
            elif task == "mixed":
                calls = replay(options["callers"]) + replay(options["references"])
                assert not accepted(task, "mcp", record, calls[:1], options)
            else:
                calls = replay(options)
            assert accepted(task, "mcp", record, calls, options), task
            assert not accepted(task, "mcp", record, calls + calls, options)

        options = expected["broken"]
        calls = replay(options)
        assert not accepted("broken", "mcp", record, calls[1:], options)
        wrong = deepcopy(calls)
        wrong[1]["state"]["input"]["workspaceId"] = "stale"
        assert not accepted("broken", "mcp", record, wrong, options)
        wrong = deepcopy(calls)
        wrong[1]["messageID"] = check["messageID"]
        assert not accepted("broken", "mcp", record, wrong, options)
        wrong = deepcopy(calls)
        wrong[1]["state"]["input"]["queries"][1]["id"] = "numbers"
        assert not accepted("broken", "mcp", record, wrong, options)
        wrong = deepcopy(calls)
        wrong[1]["state"]["output"] = json.dumps(expected["patterns"][0][1])
        assert not accepted("broken", "mcp", record, wrong, options)

        totals = replay(expected["totals"])
        del totals[0]["state"]["input"]["language"]
        assert not accepted("totals", "mcp", record, totals, expected["totals"])

    prefix = shlex.join([binary.as_posix(), "--workspace-root", root.as_posix()])
    for task, command in {
        "apis": "search outline --item units/beta.py --item kit/core.ts",
        "kinds": "search definitions --file units/alpha.py --kind import --kind function",
        "totals": "search metrics --language python --scope units/alpha.py --scope units/beta.py --totals-only",
        "changes": "search callers --impact --scope billing --depth 2 " + " ".join(
            "--change " + shlex.quote(json.dumps(c)) for c in expected["changes"][0][0]["changes"]),
    }.items():
        options = expected[task]
        call = event("shell", dict(command=prefix + " " + command), options[0][1])
        assert accepted(task, "cli", record, [call], options), task
        assert not accepted(task, "cli", record, [call, call], options)

    args, data = expected["patterns"][0]
    payload = json.dumps({k: v for k, v in args.items() if k != "tool"})
    for value in (shlex.quote(payload), "- <<'JSON'\n" + payload + "\nJSON"):
        command = prefix + " call batch_search --args " + value
        call = event("shell", dict(command=command), data)
        assert accepted("patterns", "cli", record, [call], expected["patterns"])
        call["state"]["input"]["command"] = command.replace("units/beta.py", "units/skip.py")
        assert not accepted("patterns", "cli", record, [call], expected["patterns"])

    args, data = expected["validation"][0]
    payload = json.dumps({k: v for k, v in args.items() if k != "tool"})
    suffix = " call query_validate --args " + shlex.quote(payload)
    call = event("shell", dict(command=prefix + suffix), data)
    assert accepted("validation", "cli", record, [call], expected["validation"])
    call["state"]["input"]["command"] = shlex.quote(binary.as_posix()) + suffix
    try:
        accepted("validation", "cli", record, [call], expected["validation"])
    except ValueError:
        pass
    else:
        raise AssertionError("Expected rejection of a command without --workspace-root")


def check_comparison():
    variants = json.loads(Path(__file__).with_name("fixtures").joinpath("inspection-variants.json").read_bytes())
    fresh = list(inspection_scenarios(dict(variants=variants)))
    assert len(fresh) == 4*len(variants)
    assert all(prompt.startswith(variants[name][i]) for name, _, i, prompt, _ in fresh)
    for fixture in ("repository-variants.json", "repository-evidence.json"):
        extra = json.loads(Path(__file__).with_name("fixtures").joinpath(fixture).read_bytes())
        follow_up = list(inspection_scenarios(dict(repository=True, variants=extra)))
        assert len(follow_up) == 4 * len(extra)
        assert all(prompt.startswith(extra[name][i]) for name, _, i, prompt, _ in follow_up)
    pairs = list(grammar_scenarios({}, cases()))
    swapped = list(grammar_scenarios({"swapped": True}, cases()))
    assert len(pairs) == len(swapped) == len(LANGUAGES) * 2
    for first, second in zip(pairs, swapped):
        assert first[0] == second[0] and first[2:] == second[2:]
        assert (first[1], second[1]) == (("mcp", "cli") if first[2] == 0 else ("cli", "mcp"))
    groups = {}
    for task, mode, _, _ in trials():
        groups.setdefault(f"{task}-{mode}", []).append(dict(answer=True, route=True, input=2 if task == "read" else 1))
    assert compare(groups, groups) == []
    assert list(overview_costs(groups)) == [("mcp", 2, 1, 2), ("cli", 2, 1, 2)]
    changed = deepcopy(groups)
    changed["partial-cli"][0]["answer"] = False
    changed["empty-mcp"][0]["route"] = False
    changed["overview-cli"][0]["input"] = 4
    assert set(compare(changed, groups)) == {"partial-cli", "empty-mcp", "overview cost cli"}
    changed["partial-cli"][1]["route"] = False
    assert compare(changed, changed) == ["partial-cli", "overview cost cli"]
    changed["overview-mcp"][0]["answer"] = False
    changed["read-mcp"][1]["route"] = False
    assert list(overview_costs(changed)) == [("mcp", 0, None, None), ("cli", 2, 2.5, 2)]
    assert "overview cost mcp" in compare(changed, groups)

    variants = json.loads(Path(__file__).with_name("fixtures").joinpath("trial-variants.json").read_bytes())
    manifest = {"variants": variants}
    follow_up = {}
    for task, mode, _, prompt in scenarios(manifest):
        if task == "read":
            assert prompt.startswith("Read all of compute.py once")
            assert any(q in prompt for q in variants["overview"])
        follow_up.setdefault(f"{task}-{mode}", []).append(dict(answer=True, route=True, input=1))
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "manifest.json").write_text("{}")
        (root / "scores.json").write_text(json.dumps(dict(groups=changed)))
        include_original(manifest, follow_up, root)
    assert len(follow_up["empty-mcp"]) == 2 and len(follow_up["partial-cli"]) == 4
    assert [a["answer"] for a in follow_up["partial-cli"]] == [False, True, True, True]
    assert manifest["includesOriginal"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(sys.argv[1]).resolve(), Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        check_routing(Path(sys.argv[1]).resolve(), Path(temp))
    check_comparison()

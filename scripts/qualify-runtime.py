"""Paired runtime-policy measurements. Use a separate invocation for profiled builds."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import statistics
import sys
import tempfile
import time

resources = runpy.run_path(str(Path(__file__).with_name("benchmark-search.py")))["process_resources"]
from check_batch import params, query
from check_concurrency import cancel, search
from check_source_limits import MIB, source
from check_workspace import wire_session, write


def fixtures(root, holdout):
    count = 48 if holdout else 32
    for i in range(count):
        write(root, f"src/f{i:03}.py", f"def entry{i}(): return {i}\n" + "value = 1\n"*400)
    write(root, "long.py", ('x = "' + 'a'*1024 + '"\n')*200)
    write(root, "dense.py", b"a=b\n"*100000)
    write(root, "api.py", "def target(): pass\n")
    for i in range(count):
        write(root, f"graph/f{i:03}.py", "from api import target\n" +
              "".join(f"def f{j}(): target()\n" for j in range(160)))
    return count


def exercise(binary, workers, root, count, repeats, profile, cap=0, symbols=False, analysis=False, impact=False,
             declarations=False, inspection=False, repository=False):
    def plan(operation, **kw):
        return dict(name="symbol_search", arguments=dict(projectRoot=str(root), operation=operation, **kw))

    def batch(n):
        return params([query(str(i), "(function_definition) @f") for i in range(n)], paths=["src"])

    validate = dict(name="query_validate", arguments=dict(language="python", query="(identifier) @x"))
    scoped = search(paths=["src"], query="(function_definition name: (identifier) @f)")
    cases = dict(query=validate, single=search(path="src/f000.py", maxMatches=4), scope=scoped,
                 outline=plan("outline", file="src/f000.py"),
                 names=plan("definitions", language="python", scope="src"),
                 graph=plan("callers", file="api.py", scope=["graph", "api.py"], target="target"),
                 narrow=plan("callees", file="graph/f000.py", scope="api.py", target="f0"),
                 small=batch(1), medium=batch(16), wide=batch(64),
                 paused=params([query("long", "(string) @s", maxMatches=200)], paths=["long.py"]))
    if symbols:
        cases.update(
            node=plan("node_at", file="src/f000.py", language="python", startByte=4, maxTextBytes=32),
            definitions=plan("definitions", language="python", scope=["src", "src/f000.py"],
                             kinds=["function", "class", "type", "method", "import"], details=True))
    if analysis:
        cases.update(
            explain=dict(name="query_validate", arguments=dict(validate["arguments"], explain=True)),
            metrics=plan("metrics", language="python", scope=["src", "src/f000.py"], details=True))
    if impact:
        change = dict(file="api.py", target="target")
        cases.update(
            impact=plan("callers", impact=True, scope=["graph", "api.py"], changes=[change, change], depth=3),
            tests=plan("tests", scope=["graph", "api.py"], **change))
    if declarations:
        items = [dict(id=str(i), file="graph/f000.py", target=f"f{i % 8}") for i in range(16)]
        cases.update(source=plan("source", file="graph/f000.py", target="f0"), group=plan("source", items=items))
    if inspection:
        file = "inspection.py"
        write(root, file, "".join(
            f"def f{i}(xs):\n" + ('    """Find the first match."""\n' if i % 2 == 0 else "") +
            "    for x in xs:\n        if x: return x\n    return None\n" for i in range(160)))
        cases.update(
            plainApi=plan("outline", file=file),
            documentedApi=plan("outline", file=file, documentation=True),
            plainScores=plan("metrics", file=file, details=True),
            explainedScores=plan("metrics", file=file, minComplexity=1, breakdown=True),
            plainNames=plan("definitions", file=file, kinds="function", maxMatches=200),
            documentedNames=plan("definitions", file=file, kinds="function", maxMatches=200, documentation=True),
            filteredNames=plan("definitions", file=file, kinds="function", prefix="f15", missingDocs=True),
            occurrences=plan("references", file="graph/f000.py", name="target", maxMatches=200))
    inventories = {}
    if repository:
        # A ring with a fixed fan-out gives an independent edge count and no self imports.
        for name, size, degree in (("tiny", 4, 1), ("large", 1024, 0), ("sparse", 256, 1), ("connected", 96, 95)):
            inventories[name] = size, degree
            for i in range(size):
                imports = "".join(f'import "./m{(i+j) % size:04}";\n' for j in range(1, degree+1))
                write(root, f"{name}/m{i:04}.ts", imports + "export function run() {}\n")
            cases[name] = plan("repository_map", scope=name, maxFiles=size)
            if degree:
                cases[name+"Reverse"] = plan("dependencies", scope=name, file=f"{name}/m0000.ts",
                                             direction="reverse", maxFiles=size)
    flags = ["--workers", str(workers), "--max-batch-queries", "64"]
    if cap:
        flags += ["--max-file-size", str(cap*MIB)]
        cases = {"boundary": plan("outline", file="boundary.py")}
    env = os.environ.copy()
    env.pop("TREEMCP_SEARCH_PROFILE_DIR", None)
    if profile:
        env["TREEMCP_SEARCH_PROFILE_DIR"] = str(root.parent)
    servers = []
    samples = []
    with wire_session(binary, root, *flags, env=env, process=servers.append) as (send, receive, request):
        pid = servers[0].pid

        def record(name, start, data=None, **details):
            elapsed = (time.perf_counter_ns()-start)/1e6
            peak, handles, rss = resources(pid)
            if data is not None:
                digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
                details.update(digest=digest, counts=data.get("stats", data.get("scanned", {}).get("treeBuilds")))
            units = workers if name in ("dense", "concurrent") else 1
            samples.append(dict(case=name, ms=round(elapsed, 3), requestsPerSec=round(1000*units/elapsed, 2),
                                peak=peak, rss=rss, handles=handles, **details))

        for rep in range(repeats+1):
            for name, spec in cases.items():
                start = time.perf_counter_ns()
                ident = send("tools/call", spec)
                if name == "paused":
                    time.sleep(.075)
                    ping = send("ping", {})
                reply, size = receive()
                assert reply["id"] == ident, reply["id"]
                data = reply["result"]["structuredContent"]
                record(name, start, data, wire=size, ident=ident)
                if name == "paused":
                    assert size > 400000 and receive()[0]["id"] == ping
                if name == "query":
                    assert data["valid"]
                elif name == "explain":
                    assert data["valid"] and data["explanation"]["captureCount"] == 1
                    assert not data["explanation"]["truncated"]
                elif name == "metrics":
                    assert data["status"] == "complete" and data["scanned"]["filesRead"] == count
                    assert data["scanned"]["treeBuilds"] == count and len(data["evidence"]["functions"]) == count
                    assert data["evidence"]["totals"]["codeLines"] == 401*count
                elif name in ("scope", "single"):
                    assert len(data["matches"]) == (count if name == "scope" else 4)
                elif "stats" in data:
                    assert not data["incomplete"] and data["stats"]["treeBuilds"] == (1 if name == "paused" else count)
                    assert sum(len(i["matches"]) for i in data["items"]) == (count if name == "small" else 200)
                elif name in ("node", "definitions"):
                    expected = 1 if name == "node" else count
                    assert data["status"] == "complete" and data["scanned"]["filesRead"] == expected
                    assert data["scanned"]["treeBuilds"] == expected
                    if name == "node":
                        assert data["evidence"]["node"]["text"] == "entry0"
                    else:
                        items = data["evidence"]["items"]
                        assert len(items) == 5 and sum(len(i["matches"]) for i in items) == count
                elif name in ("plainApi", "documentedApi", "plainScores", "explainedScores", "plainNames",
                              "documentedNames", "filteredNames", "occurrences"):
                    assert data["status"] == "complete" and data["scanned"]["treeBuilds"] == data["scanned"]["filesRead"] == 1
                    evidence = data["evidence"]
                    if name == "occurrences":
                        assert [r["role"] for r in evidence["references"]] == ["import"] + ["call"]*160
                    elif name.endswith("Scores"):
                        assert len(evidence["functions"]) == 160
                        assert all(("breakdown" in r) == (name == "explainedScores") for r in evidence["functions"])
                        assert all(r["complexity"] == 3 for r in evidence["functions"])
                    else:
                        rows = evidence["entries"] if name.endswith("Api") else evidence["items"][0]["matches"]
                        assert len(rows) == (6 if name == "filteredNames" else 160)
                        assert all(("documentation" in r) != name.startswith("plain") for r in rows)
                        if name.startswith("documented"):
                            assert sum("summary" in r["documentation"] for r in rows) == 80
                elif name.removesuffix("Reverse") in inventories:
                    files, degree = inventories[name.removesuffix("Reverse")]
                    assert data["scanned"]["treeBuilds"] == data["scanned"]["filesRead"] == files
                    if name.endswith("Reverse"):
                        assert data["status"] == "complete" and len(data["evidence"]["imports"]) == degree
                    else:
                        inventory = data["evidence"]["inventory"]
                        assert inventory["files"] == inventory["declarations"] == files
                        assert inventory["importCount"] == inventory["resolvedImportCount"] == files * degree
                        assert inventory["referencedModuleCount"] == (files if degree else 0)
                        assert data["status"] == ("clipped" if degree and files > 10 else "complete")
                        assert all(row["importers"] == degree for row in inventory["frequentlyReferenced"])
                elif name in ("source", "group"):
                    assert data["status"] == "complete" and data["scanned"]["filesRead"] == data["scanned"]["treeBuilds"] == 1
                    rows = data["evidence"]["results"] if name == "group" else [data["evidence"]]
                    assert len(rows) == (16 if name == "group" else 1)
                    assert all(row["source"]["text"] == f"def f{i % 8}(): target()" for i, row in enumerate(rows))
                elif name in ("graph", "impact", "tests"):
                    assert data["status"] == "clipped" and data["scanned"]["treeBuilds"] == count+1
                    assert len(data["evidence"]["edges"]) == 127
                    if name == "impact":
                        assert len(data["evidence"]["impact"]) == 128
                        assert data["evidence"]["changes"] == [dict(status="mapped", node=0)]*2
                    if name == "tests":
                        assert data["evidence"]["tests"] == [] and not data["absenceSupported"]
                else:
                    assert data["status"] == "complete", (name, str(data)[:200])
            if cap:
                start = time.perf_counter_ns()
                ids = {send("tools/call", cases["boundary"]) for _ in range(workers)}
                for _ in range(workers):
                    reply, _ = receive()
                    ids.remove(reply["id"])
                    assert reply["result"]["structuredContent"] == data
                record("concurrent", start, data)
                start = time.perf_counter_ns()
                dense = plan("outline", file="high.py")
                ids = {send("tools/call", dense) for _ in range(workers)}
                assert request("ping", {}) == {}
                for _ in range(workers):
                    reply, _ = receive()
                    ids.remove(reply["id"])
                    data = reply["result"]["structuredContent"]
                    assert data["status"] == "failed" and "parser allocation budget" in data["message"]
                record("dense", start, data)
                assert request("tools/call", validate)["structuredContent"]["valid"]
            else:
                # Keep both coordinators busy while measuring a short single. Drain every reply.
                for _ in range(4):
                    waiting = {send("tools/call", batch(16)), send("tools/call", scoped)}
                    start = time.perf_counter_ns()
                    short = send("tools/call", validate)
                    for _ in range(3):
                        reply, _ = receive()
                        data = reply["result"]["structuredContent"]
                        if reply["id"] == short:
                            assert data["valid"]
                            record("short", start, ident=short)
                        else:
                            waiting.remove(reply["id"])
                            assert not data["incomplete"]
                    assert not waiting
            # Reserve all 14 MiB of tool output, then verify overload and recovery.
            heavy = search(path="high.py" if cap else "dense.py")
            if symbols:
                heavy = plan("definitions", file="dense.py", kinds=["method", "variable"], details=True)
            if analysis:
                heavy = plan("metrics", file="dense.py", details=True)
            ids = [send("tools/call", heavy) for _ in range(18)]
            for ident in ids[14:]:
                reply, _ = receive()
                assert reply["id"] == ident and reply["error"]["code"] == -32001, reply["id"]
            if profile and cap:
                time.sleep(.15)  # Include in-flight parser cleanup in the instrumented series.
            start = time.perf_counter_ns()
            for ident in reversed(ids[:14]):
                cancel(send, ident)
            assert request("ping", {}) == {}
            assert request("tools/call", validate)["structuredContent"]["valid"]
            record("recovery", start, rejected=4)
            if rep == 0:
                samples.clear()
    if profile:
        events = [json.loads(line) for line in (root.parent/f"{pid}.jsonl").read_text().splitlines()]
        stamps = defaultdict(dict)
        for e in events:
            stamps[e.get("id")][e["event"]] = e
        for s in samples:
            evt = stamps[s.get("ident")]
            if "dequeued" in evt:
                s["queueUs"] = (evt["dequeued"]["timeNs"] - evt["admitted"]["timeNs"])//1000
                phases = evt["finished"]["phases"]
                s["readParse"] = [phases[x]["calls"] for x in ("read", "parse")]
                if s["case"] == "explain":
                    assert s["readParse"] == [0, 0] and phases["compile"]["calls"] == 1, s
                if s["case"] in ("node", "definitions", "metrics", "source", "group"):
                    assert s["readParse"] == [s["counts"]]*2, s
        metrics = {key: [e["bytes"] for e in events if e["event"] == key]
                   for key in ("graphIndexBytes", "batchTextBytes", "parseAllocationBytes")}
        metrics["parseAllocationBytes"] = max(metrics["parseAllocationBytes"])
        metrics["cleanupUs"] = [(e["released"]["timeNs"] - e["cancel"]["timeNs"])//1000
                                for e in stamps.values() if "cancel" in e and "released" in e]
        assert metrics["cleanupUs"] and (cap or metrics["graphIndexBytes"])
    else:
        metrics = {}
    return dict(workers=workers, cap=cap, samples=samples, profile=metrics)


def check(runs):
    digests = {}
    medians = {}
    for r in runs:
        times = defaultdict(list)
        for s in r["samples"]:
            key = (r["cap"], s["case"])
            if "digest" in s:
                assert s["digest"] == digests.setdefault(key, s["digest"]), key
            times[s["case"]].append(s["ms"])
            assert s["peak"] < 2560*MIB and s["ms"] < 15000, (key, s["peak"], s["ms"])
            if s["case"] == "dense":
                # All refusals have arrived. Allow two input buffers per worker
                # and the recovery margin, even on the first measured cycle.
                limit = (128 + 2*r["workers"]*r["cap"])*MIB
                assert s["rss"] <= limit, (key, r["workers"], s["rss"], limit)
        steady = [s for s in r["samples"] if s["case"] == "recovery"]
        assert steady[-1]["handles"] <= steady[0]["handles"] + 4
        assert steady[-1]["rss"] <= steady[0]["rss"] + 128*MIB
        for name, series in times.items():
            median = statistics.median(series)
            worker = r["workers"]
            medians[r["build"], worker, name] = median
            if name in ("short", "recovery"):
                assert sorted(series)[math.ceil(len(series)*.95)-1] < 200, series
            if not r["cap"] and r["build"] == "candidate" and ("reference", worker, name) in medians:
                baseline = medians["reference", worker, name]
                assert median <= baseline*1.4+4, (name, worker, baseline, median)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--analysis", action="store_true", help="Measure metrics and query explanation")
    parser.add_argument("--symbols", action="store_true", help="Exercise stage 9 on a candidate build")
    parser.add_argument("--impact", action="store_true", help="Measure related tests and multi-root impact")
    parser.add_argument("--repository", action="store_true", help="Measure module scans and reverse traversal")
    parser.add_argument("--inspection", action="store_true", help="Compare optional documentation and decision detail")
    parser.add_argument("--source", action="store_true", help="Measure one and sixteen declaration selections")
    parser.add_argument("--sizes", action="store_true")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4, 8])
    args = parser.parse_args()
    if (args.analysis or args.symbols or args.impact or args.source or args.inspection or args.repository) and (args.sizes or args.reference):
        parser.error("--analysis, --symbols, --impact, --source, --inspection and --repository require a candidate without --sizes or --reference")
    if args.repeats < 1 or args.reference and (args.sizes or args.profile):
        parser.error("Use positive repeats and compare reference builds only in the default Release matrix")
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp, "project")
        count = fixtures(root, args.holdout)
        for cap in ([8, 16, 32] if args.sizes else [0]):
            if cap:
                write(root, "boundary.py", source(cap*MIB))
                write(root, "high.py", b"x\n"*(cap*MIB//2) if args.holdout else b"a=b\n"*(cap*MIB//4))
            for workers in args.workers:
                for label, program in (("reference", args.reference), ("candidate", args.candidate)):
                    if not program or (cap and label == "reference"):
                        continue
                    print(label, workers, cap, flush=True)
                    run = exercise(program.resolve(), workers, root, count, args.repeats, args.profile, cap, args.symbols,
                                   args.analysis, args.impact, args.source, args.inspection, args.repository)
                    runs.append(dict(build=label, sha256=hashlib.sha256(program.read_bytes()).hexdigest(), **run))
                    args.output.write_text(json.dumps(dict(files=count, runs=runs))+"\n")
    check(runs)
    print("Passed", flush=True)


if __name__ == "__main__":
    main()

"""Run the same symbol_search contract over stdio MCP and one-shot CLI."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import wire_session, write


def check_budgets(root, call):
    # The 16 KiB limit applies to compact JSON after default expansion, in UTF-8.
    args = dict(operation="definitions", language="python", scope="limits", kinds="function")
    patterns = [f"{i:03}" + "x"*247 for i in range(63)]
    preview = call(dict(args, include=patterns + ["π"], dryRun=True), "planned")
    encoded = json.dumps(preview["plan"], ensure_ascii=False, separators=(",", ":")).encode()
    tail = "π" + "z" * (16 * 1024 - len(encoded))
    exact = call(dict(args, include=patterns + [tail], dryRun=True), "planned")
    assert len(json.dumps(exact["plan"], ensure_ascii=False, separators=(",", ":")).encode()) == 16 * 1024
    oversized = dict(args, include=patterns + [tail + "z"])
    rejected = call(oversized, "invalid")
    assert "16 KiB" in rejected["message"] and "scanned" not in rejected
    assert call(dict(oversized, dryRun=True), "invalid") == rejected

    # Keep useful results even after the diagnostics list fills up. A clipped
    # list of diagnostics must not turn incomplete work into an absence claim.
    file = "limits/valid.py"
    write(root, file, "def keep(): pass\n")
    missing = [f"limits/missing{i:02}.py" for i in range(17)]
    for operation, extra in (("definitions", {}), ("metrics", {}), ("callers", dict(file=file, target="keep"))):
        for count in (16, 17):
            data = call(dict(operation=operation, language="python", scope=[file, *missing[:count]], **extra), "partial")
            assert data["clipped"] == (count == 17)
            assert data["limitsReached"] == (["metadata"] if count == 17 else [])
            assert [item["path"] for item in data["diagnostics"]] == missing[:16]
            assert data["scanned"] == dict(files=[file], filesRead=1, treeBuilds=1, filesTruncated=False)
            evidence = data["evidence"]
            if operation == "definitions":
                classes, functions = evidence["items"]
                assert classes == dict(kind="class", status="partial", absenceSupported=False, matches=[])
                assert functions["status"] == "partial" and not functions["absenceSupported"]
                assert [hit["name"] for hit in functions["matches"]] == ["keep"]
            elif operation == "metrics":
                assert evidence["totals"]["functions"] == 1
            else:
                assert [n["qualifiedName"] for n in evidence["nodes"]] == ["keep"] and not evidence["edges"]

    # Diagnostics produced after the scan share the same budget.
    args = dict(operation="dependencies", file=file, scope=missing[:16], destination=missing[-1])
    data = call(args, "partial")
    assert data["clipped"] and data["limitsReached"] == ["metadata"]
    assert [item["path"] for item in data["diagnostics"]] == missing[:16]

    # The list of scanned paths has its own byte limit. The final file must
    # still contribute evidence even though it cannot appear in that list.
    paths = ["paths/api.py"] + [f"paths/{'λ'*96}{i:03}.py" for i in range(180)]
    write(root, paths[0], "def run(): pass\n")
    for path in paths[1:-1]:
        write(root, path, "pass\n")
    write(root, paths[-1], "from paths.api import run\ndef last(): run()\n")
    for operation, extra in (("definitions", dict(kinds="function", name="last")),
                             ("callers", dict(file=paths[0], target="run"))):
        data = call(dict(language="python", operation=operation, scope="paths", **extra), "clipped")
        scanned = data["scanned"]
        assert data["limitsReached"] == ["metadata"] and data["clipped"] and scanned["filesTruncated"]
        assert scanned["filesRead"] == scanned["treeBuilds"] == len(paths)
        count = len(scanned["files"])
        assert 0 < count < len(paths) and scanned["files"] == paths[:count]
        costs = [len(json.dumps([p], ensure_ascii=False).encode()) for p in paths]
        assert sum(costs[:count]) <= 32 * 1024 < sum(costs[:count+1])
        if operation == "definitions":
            hit, = data["evidence"]["items"][0]["matches"]
            assert hit["path"] == paths[-1] and hit["name"] == "last"
        else:
            edge, = data["evidence"]["edges"]
            assert data["evidence"]["nodes"][edge["caller"]]["path"] == paths[-1]

    # Each path costs exactly 128 bytes as a single-element JSON array.
    paths = [f"p/{i:03}" + "x"*116 + ".py" for i in range(257)]
    for i, path in enumerate(paths):
        write(root, path, "def run(): pass\n" if i == 0 else "")
    for operation, extra in (("metrics", dict(language="python", totalsOnly=True)),
                             ("callers", dict(file=paths[0], target="run"))):
        args = dict(operation=operation, scope="p", maxFiles=257, **extra)
        data = call(dict(args, exclude=[paths[-1]]), "empty" if operation == "callers" else "complete")
        assert data["scanned"]["files"] == paths[:-1] and not data["scanned"]["filesTruncated"]
        data = call(args, "clipped")
        assert data["limitsReached"] == ["metadata"]
        assert data["scanned"] == dict(files=paths[:-1], filesTruncated=True, filesRead=257, treeBuilds=257)


def check_outlines(root, call, search):
    file = "group/api.py"
    path = write(root, file, "@trace\ndef run(): return 1\n\nclass Box:\n    def use(self): run()\n")
    write(root, "group/empty.py", "")
    write(root, "group/bad.py", "def invalid(:\n")
    write(root, "group/dual.h", "void start(void);\n")
    a = dict(id="1", file=file)
    b = dict(id="2", file="group/empty.py")
    items = [a, b, dict(a, id="3")]
    args = dict(operation="outline", items=items, explicitRanges=True)
    preview = call(dict(args, dryRun=True), "planned")
    assert "scanned" not in preview and "language" not in preview["plan"]
    assert preview["plan"]["items"] == [dict(item, language="python") for item in items]
    data = call(args, "complete")
    assert data["plan"] == preview["plan"]
    assert search("outline", "--item", file, "--item", b["file"], "--item", file, "--explicit-ranges") == data
    assert data["scanned"] == dict(files=[file, b["file"]], filesRead=2, treeBuilds=2, filesTruncated=False)
    first, second, third = data["evidence"]["results"]
    assert dict(first, id="3") == third and second["status"] == "empty" and second["absenceSupported"]
    assert first["entries"] == call(dict(operation="outline", file=file, explicitRanges=True), "complete")["evidence"]["entries"]
    assert first["entries"][-1]["parent"] == 1
    assert call(dict(args, items=[b]), "empty")["absenceSupported"]
    # The ID limit counts UTF-8 bytes. Defaults preserve the original outline format.
    boundary = "\u03c0" * 64
    grouped = call(dict(operation="outline", items=[dict(a, id=boundary)]), "complete")
    row, = grouped["evidence"]["results"]
    single = call(dict(operation="outline", file=file), "complete")
    assert row["id"] == boundary and row["entries"] == single["evidence"]["entries"]
    entry = first["entries"][0]
    assert "range" not in entry and entry["declarationRange"]["startByte"] == 0
    found = dict(operation="definitions", file=file, name="run", explicitRanges=True, kinds="function")
    hit, = call(found, "complete")["evidence"]["items"][0]["matches"]
    assert hit == dict(path=file, name="run", nameRange=entry["nameRange"], declarationRange=entry["declarationRange"])
    assert call(found, "complete") == search("definitions", "--file", file, "--name", "run", "--explicit-ranges",
                                             "--kind", "function")
    byte = hit["nameRange"]["startByte"]
    node = call(dict(operation="node_at", file=file, startByte=byte), "complete")
    assert node["evidence"]["node"]["range"] == hit["nameRange"]
    target = dict(operation="callers", file=file, scope=file, target=entry["qualifiedName"])
    call(dict(target, startByte=byte), "stale")
    edge, = call(dict(target, startByte=hit["declarationRange"]["startByte"]), "complete")["evidence"]["edges"]
    assert edge["range"]["startRow"] == 4
    dual = dict(id="c", file="group/dual.h", language="c")
    mixed = [dual, a, dict(dual, id="cpp", language="cpp"), dict(id="missing", file="group/gone.py"),
             dict(id="syntax", file="group/bad.py"), b]
    data = call(dict(args, items=mixed), "partial")
    assert data["scanned"]["filesRead"] == 4 and data["scanned"]["treeBuilds"] == 5
    rows = data["evidence"]["results"]
    assert [r["id"] for r in rows] == [item["id"] for item in mixed]
    assert [r["status"] for r in rows] == ["complete"] * 3 + ["failed", "partial", "empty"]
    assert rows[3]["message"] and rows[4]["hasSyntaxErrors"] and data["hasSyntaxErrors"]
    assert not data["clipped"] and not data["absenceSupported"]
    for bad in (dict(file=file), dict(language="python"), dict(scope="group"), dict(items=[]),
                dict(items=[a, a]), dict(items=[dict(a, id=" ")]), dict(items=[dict(a, id=boundary + "x")]),
                dict(items=[dict(a, id=str(i)) for i in range(17)]), dict(items=[dict(a, language="cpp")]),
                dict(items=[a, dict(b, file="../invalid.py")]), dict(items=[dict(a, file="group/dual.h")]),
                dict(items=[dict(a, other=True)]), dict(operation="metrics"), dict(operation="node_at")):
        for dry in (False, True):
            assert "scanned" not in call(dict(args, **bad, dryRun=dry), "invalid")
    clipped = call(dict(args, maxEntries=1), "clipped")
    assert clipped["limitsReached"] == ["maxEntries"] and clipped["evidence"]["results"][1]["status"] == "empty"
    path.write_bytes(b"def changed(): pass\n")
    assert call(args, "complete")["evidence"]["results"][2]["entries"][0]["name"] == "changed"
    path.write_bytes(b"def large(): pass\n" * 1024)
    huge = call(dict(args, maxEntries=1024), "clipped")
    assert "outputBytes" in huge["limitsReached"] and huge["scanned"]["filesRead"] == 1
    assert [r["status"] for r in huge["evidence"]["results"]] == ["clipped", "skipped", "skipped"]
    path.unlink()
    assert call(args, "partial")["evidence"]["results"][0]["status"] == "failed"


def check_defaults(call, graph, outline):
    # Check implicit and explicit values on both sides of every shared option.
    defaults = [
        (graph, "depth", 1, 2),
        (dict(graph, operation="tests"), "depth", 3, 1),
        (dict(operation="dependencies", scope="src", file="src/a.py"), "direction", "forward", "reverse"),
        (dict(operation="repository_map", scope="src"), "maxEntries", 10, 5),
        (outline, "maxEntries", 256, 5),
        (dict(outline, operation="node_at", startByte=0), "maxTextBytes", 0, 10),
        (dict(outline, operation="source", target="run"), "maxTextBytes", 4096, 10),
        (dict(outline, documentation=True), "maxDocBytes", 256, 10),
    ]
    for args, field, default, explicit in defaults:
        preview = dict(args, dryRun=True)
        assert call(preview, "planned")["plan"][field] == default
        assert call({**preview, field: explicit}, "planned")["plan"][field] == explicit
    for args in (outline, dict(outline, missingDocs=True)):
        assert "maxDocBytes" not in call(dict(args, dryRun=True), "planned")["plan"]


def check(binary, root, request):
    def call(args, status):
        result = request("tools/call", {"name": "symbol_search", "arguments": dict(args, projectRoot=str(root))})
        cli = subprocess.run([binary, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                             input=json.dumps(args).encode(), capture_output=True, check=True, timeout=20)
        assert not result.get("isError"), result
        data = result["structuredContent"]
        assert data == json.loads(cli.stdout) and cli.stdout == (result["content"][0]["text"] + "\n").encode()
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (
            status, str(args)[:300], str(data)[:500])
        assert "projectRoot" not in data.get("plan", {})
        return data

    names = dict(operation="definitions", kinds="function", scope=["src"], language="python")
    both = dict(names, kinds=["class", "function"])
    outline = dict(operation="outline", file="src/a.py", language="python")
    graph = dict(operation="callers", language="cpp", target="seal", file="flow/vault.h", scope=["flow"])
    check_defaults(call, graph, outline)
    for args in [dict(names, file="src/a.py"), dict(names, scope=["../outside"]), dict(names, include=["src/"]),
                 dict(outline, maxFiles=2), dict(outline, file="."), dict(outline, exclude=["test"]),
                 dict(names, depth=1), dict(names, query="bad"), dict(names, maxMatches=0),
                 dict(graph, target=" "), dict(graph, signature="void seal()", startByte=1),
                 {k: v for k, v in graph.items() if k != "scope"}, dict(graph, maxMatches=2)]:
        call(dict(args, dryRun=True), "invalid")
    call(dict(names, dryRun="true"), "invalid")
    for args in (dict(names, include=["src/"]), dict(graph, exclude=["../bad"]), dict(names, exclude=["a//b"])):
        assert call(args, "invalid") == call(dict(args, dryRun=True), "invalid")
    call(dict(names, language="c", kinds="class"), "unsupported")
    call(dict(names, operation="unknown"), "unsupported")
    call(dict(names, language="unknown"), "unsupported")
    call(dict(graph, language=None), "invalid")
    call({k: v for k, v in graph.items() if k != "language"}, "invalid")
    call({k: v for k, v in names.items() if k != "language"}, "invalid")
    for bad in ([], "", ["function", "function"], ["class", 1], ["function", "class", "function"], "invalid"):
        call(dict(names, kinds=bad), "invalid")
    for bad in ([], 0, ["src", None], [""]):
        call(dict(names, scope=bad), "invalid")
    for bad in (dict(outline, kinds="function"), dict(graph, kinds=["class"]), dict(names, paths=["src"]),
                dict(outline, path="other.py"), dict(outline, language="cpp")):
        call(bad, "invalid")
    plans = []
    for args in (names, both, outline, graph):
        prior = call(dict(args, dryRun=True), "planned")
        assert not {"scanned", "evidence"}.intersection(prior)
        plans.append(prior["plan"])
    assert [plan["strategy"] for plan in plans] == [
        "structural_search", "batch_search", "file_skeleton", "call_graph"]
    assert call(dict(names, kinds=["function"], scope="src", dryRun=True), "planned")["plan"] == plans[0]
    assert call(dict(both, kinds=["function", "class"], dryRun=True), "planned")["plan"] == plans[1]
    assert call(dict(operation="definitions", language="python", scope="src", dryRun=True), "planned")["plan"] == plans[1]
    assert call(dict(operation="outline", file="src/a.py", dryRun=True), "planned")["plan"] == plans[2]
    languages = request("tools/call", {"name": "languages"})["structuredContent"]["languages"]
    for language in languages:
        for suffix in language["extensions"]:
            if suffix == ".h":  # Ambiguous without an explicit grammar, checked below.
                continue
            inferred = call(dict(operation="outline", file="src/a" + suffix, dryRun=True), "planned")
            assert inferred["plan"]["language"] == language["id"], (suffix, inferred)
    call(dict(operation="outline", file="unknown.txt"), "invalid")
    call(dict(graph, language="python"), "invalid")
    call(dict(outline, operation="functions"), "unsupported")
    call(dict(names, operation="classes_and_functions"), "unsupported")
    call(outline, "failed")
    write(root, "src/a.py", "class Worker:\n    async def refresh(self): return 'secret body'\n")
    write(root, "src/b.py", "def dispatch(): pass\n")
    write(root, "flow/vault.h", "struct Gauge {\n    static int seal() { return 1; }\n};\n\n"
          "struct Vault {\n    static void seal() {}\n};\n")
    write(root, "flow/jobs.cpp", '#include "vault.h"\nvoid store() {\n    Vault::seal();\n}\n'
          "template<class T>\nvoid indirect(T& item) {\n    item.seal();\n}\n")
    write(root, "flow/entry.cpp", "void store();\nint launch() {\n    store();\n    return 0;\n}\n")
    for args, plan in zip((names, both, outline, graph), plans):
        assert call(args, "ambiguous" if args == graph else "complete")["plan"] == plan
    def search(*args, reject=False):
        result = subprocess.run([binary, "--workspace-root", root, "search", *args],
                                cwd=root / "src", capture_output=True, timeout=20)
        if reject:
            assert result.returncode == 2 and result.stderr and not result.stdout, (args, result)
            return
        assert result.returncode == 0 and not result.stderr, (args, result)
        return json.loads(result.stdout)

    batch = call(both, "complete")
    for literal in ("--qmljsdebugger", "-qmljsdebugger", "--qmljsdebugger=debug"):
        argv = ["definitions", "--file", "missing.py"]
        preview = search(*argv, "--name", literal, "--dry-run", "--details")
        assert preview == search(*argv, "--name=" + literal, "--dry-run", "--details")
        assert preview["status"] == "planned" and preview["plan"]["name"] == literal and preview["plan"]["details"]
    search("definitions", "--qmljsdebugger=debug", "--file", "missing.py", "--dry-run", reject=True)
    duplicate = call(dict(both, include=["*.py"] * 64, exclude=["b.py"] * 2), "complete")
    assert duplicate["scanned"]["files"] == ["src/a.py"]
    for option, op, value, extra in (
        ("name", "definitions", "dispatch", []),
        ("target", "callees", "dispatch", ["--scope", "src"]),
        ("signature", "callees", "def dispatch():", ["--scope", "src", "--target", "dispatch"]),
    ):
        text = "\ufeff" + value
        argv = [op, "--file", "src/b.py", *extra]
        separate = search(*argv, "--" + option, text)
        assert separate == search(*argv, "--" + option + "=" + text)
        assert separate["plan"][option] == text
        opts = dict(operation=op, file="src/b.py")
        if op == "callees":
            opts.update(scope="src", target="dispatch")
        opts[option] = text
        assert separate == call(opts, "empty" if op == "definitions" else "stale")
    assert search("definitions", "--scope", "src", "--language", "python",
                  "--kind", "class", "--kind", "function") == batch
    assert search("outline", "--file", "src/a.py") == call(outline, "complete")
    assert search("definitions", "--language", "python", "--scope", "src", "--kind", "function",
                  "--include", "*.py", "--exclude", "a.py", "--max-matches", "1", "--deadline-ms", "10000") == call(
                      dict(names, include=["*.py"], exclude=["a.py"], maxMatches=1, deadlineMs=10000), "complete")
    assert search("outline", "--file", "src/a.py", "--scope", "src")["status"] == "invalid"
    assert search("definitions", "--file", "src/a.py", "--kind", "function",
                  "--kind", "function")["status"] == "invalid"
    assert search("definitions", "--scope", "src", "--scope", "flow", "--language", "python",
                  "--dry-run") == call(dict(both, scope=["src", "flow"], dryRun=True), "planned")
    # Project-relative previews must be equivalent from a nested working
    # directory, including defaults and errors that precede file access.
    previews = {
        "repository_map": (dict(scope="src"), ["--scope", "src"]),
        "dependencies": (dict(scope="src"), ["--scope", "src"]),
        "outline": ({}, []),
        "source": (dict(target="dispatch", kind="function"), ["--target", "dispatch", "--kind", "function"]),
        "references": (dict(name="dispatch"), ["--name", "dispatch"]),
        "definitions": (dict(kinds="function"), ["--kind", "function"]),
        "node_at": (dict(startByte=4), ["--start-byte", "4"]),
        "metrics": (dict(details=True), ["--details"]),
        "callers": (dict(scope="src", target="dispatch"), ["--scope", "src", "--target", "dispatch"]),
        "tests": (dict(scope="src", target="dispatch"), ["--scope", "src", "--target", "dispatch"]),
        "callees": (dict(scope="src", target="dispatch"), ["--scope", "src", "--target", "dispatch"]),
    }
    assert all(set(entry["operations"]) == previews.keys() for entry in languages)
    for operation, (options, flags) in previews.items():
        args = dict(operation=operation, language="python", file="src/b.py", **options)
        options = [operation, "--file", "src/b.py", "--language", "python", *flags]
        if operation == "repository_map":
            del args["file"]
            del options[1:3]
        preview = call(dict(args, dryRun=True), "planned")
        assert search(*options, "--dry-run") == preview
        actual = call(args, "empty" if operation in ("callers", "callees", "tests", "dependencies") else "complete")
        assert search(*options) == actual and preview["plan"] == actual["plan"]
    unsupported = dict(operation="definitions", language="c", file="absent.h", kinds="method")
    for dry in (True, False):
        assert search("definitions", "--language", "c", "--file", "absent.h", "--kind", "method",
                      *(["--dry-run"] if dry else [])) == call(dict(unsupported, dryRun=dry), "unsupported")
    for args in [("--file", "a", "--file", "b"), ("--max-files", "abc"), ("--args", "{}"),
                 ("--project-root", "other"), ("extra",)]:
        search("outline", *args, reject=True)
    search("source", "--item", '{"id":"x","file":"a.py","target":"one","target":"two"}', reject=True)
    search("callers", "--scope", ".", "--impact", "--change",
           '{"file":"a.py","target":"one","target":"two"}', reject=True)
    assert batch["scanned"]["treeBuilds"] == 2 and "secret body" not in json.dumps(batch)
    classes, functions = batch["evidence"]["items"]
    assert [entry["name"] for entry in classes["matches"]] == ["Worker"]
    assert [(e["name"], e["range"]["startRow"]) for e in functions["matches"]] == [("refresh", 1), ("dispatch", 0)]
    clipped = call(dict(both, maxMatches=1), "clipped")
    assert [item["status"] for item in clipped["evidence"]["items"]] == ["complete", "clipped"]
    assert clipped["limitsReached"] == ["maxMatches"]
    partial = call(dict(both, maxFiles=1), "partial")
    assert partial["scanned"]["files"] == ["src/a.py"] and partial["limitsReached"] == ["maxFiles"]
    assert partial["evidence"]["items"] == [
        dict(classes, status="partial"), dict(functions, status="partial", matches=functions["matches"][:1])]
    call(dict(names, kinds="class", include=["src/*.py"], exclude=["a.py"]), "empty")
    call(dict(outline, operation="definitions", kinds="function"), "complete")
    assert call(dict(outline, maxEntries=1), "clipped")["limitsReached"] == ["maxEntries"]
    assert call(dict(outline, maxSignatureBytes=3), "clipped")["limitsReached"] == ["maxSignatureBytes"]
    call(dict(names, scope=["src", "missing"]), "partial")
    write(root, "src/b.py", "class " + "X" * 1050 + ": pass\n")
    names_by_kind = call(both, "clipped")["evidence"]["items"]
    assert names_by_kind[0]["matches"][-1]["nameTruncated"]
    assert names_by_kind[1]["status"] == "complete"
    write(root, "src/b.py", "def bad(:\n")
    call(names, "partial")
    ambiguous = call(graph, "ambiguous")
    assert [e["startByte"] for e in ambiguous["candidates"]] == [19, 74], ambiguous
    assert [e["startRow"] for e in ambiguous["candidates"]] == [1, 5]
    traced = call(dict(graph, signature="void seal()"), "complete")
    assert search("callers", "--file", "flow/vault.h", "--scope", "flow", "--target", "seal",
                  "--signature", "void seal()", "--language", "cpp") == traced
    assert traced["unresolvedDispatch"] and traced["scanned"]["treeBuilds"] == 3
    evidence = traced["evidence"]
    assert evidence["nodes"][0]["qualifiedName"] == "Vault::seal"
    assert evidence["nodes"][0]["range"]["startByte"] == 74
    assert evidence["edges"][0]["range"]["startRow"] == 2
    assert evidence["unresolved"][0]["range"]["startRow"] == 6
    assert call(dict(graph, target="Vault::seal", startByte=74), "complete")["evidence"] == evidence
    call(dict(graph, signature="float seal()"), "stale")
    call(dict(graph, target="Vault::seal", startByte=19), "stale")
    only = call(dict(graph, target="Vault::seal", maxFiles=1), "partial")
    qualified = dict(operation="callers", file="flow/vault.h", scope="flow", target="Vault::seal", maxFiles=1)
    assert call(qualified, "partial") == only
    assert call(dict(qualified, dryRun=True), "planned")["plan"] == only["plan"]
    assert search("callers", "--file", "flow/vault.h", "--scope", "flow", "--target", "Vault::seal",
                  "--max-files", "1") == only
    call(dict(qualified, language="c"), "invalid")
    call(dict(qualified, file="flow/vault.unknown"), "invalid")
    call(dict(operation="outline", file="flow/vault.h"), "invalid")
    assert only["limitsReached"] == ["maxFiles"] and only["scanned"]["files"] == ["flow/vault.h"]
    chain = dict(graph, operation="callees", file="flow/entry.cpp", target="launch", depth=2)
    assert len(call(chain, "complete")["evidence"]["edges"]) == 2
    assert call(dict(chain, maxEdges=1), "clipped")["limitsReached"] == ["maxEdges"]
    call(dict(chain, maxNodes=1), "clipped")
    write(root, "flow/vault.h", "".join(f"void seal(Type{i} x) {{}}\n" for i in range(12)))
    overloads = call(graph, "ambiguous")
    assert overloads["clipped"] and len(overloads["candidates"]) == 8
    call(dict(graph, signature="void seal(Type9 x)", scope=[graph["file"]]), "empty")
    call(dict(graph, signature="void seal()"), "stale")
    write(root, "mixed.cpp", "".join(f"namespace N{i} {{void f(int x){{}}}}\n" for i in range(8)) +
          "".join(f"namespace Z{i} {{void f(double x){{}}}}\n" for i in range(2)))
    match = call(dict(operation="callees", file="mixed.cpp", scope="mixed.cpp", target="f",
                      signature="void f(double x)"), "ambiguous")
    assert not match["clipped"]
    assert [c["qualifiedName"] for c in match["candidates"]] == ["Z0::f", "Z1::f"]

    write(root, "lib/cache.hpp", "struct Cache { static void clear() {} };\n")
    write(root, "lib/use.cpp", '#include "cache.hpp"\nvoid reset() { Cache::clear(); }\n')
    header = dict(file="lib/cache.hpp", operation="outline")
    assert call(header, "complete")["plan"]["language"] == "cpp"
    call(dict(header, language="c"), "invalid")
    callers = call(dict(header, operation="callers", scope="lib", target="clear"), "complete")
    assert callers["plan"]["language"] == "cpp"
    assert search("callers", "--file", "lib/cache.hpp", "--scope", "lib", "--target", "clear") == callers
    nodes = callers["evidence"]["nodes"]
    edge, = callers["evidence"]["edges"]
    assert nodes[edge["caller"]]["qualifiedName"] == "reset"
    assert nodes[edge["callee"]]["qualifiedName"] == "Cache::clear"

    write(root, "valid.py", "def dispatch(): pass\n")
    for content, reason in ((b"x\0y", "NUL"), (b"\xff", "invalid UTF-8")):
        (root / "binary.py").write_bytes(content)
        scope = ["valid.py", "binary.py"]
        raw = dict(paths=scope, language="python", query="(identifier) @name")
        low = subprocess.check_output([binary, "--workspace-root", root, "call", "structural_search", "--args", "-"],
                                      input=json.dumps(raw).encode(), timeout=20)
        assert not json.loads(low)["incomplete"]
        for operation, status in (("definitions", "complete"), ("metrics", "complete"), ("callers", "empty")):
            opts = dict(operation=operation, scope=scope, language="python")
            if operation == "callers":
                opts.update(file="valid.py", target="dispatch")
            result = call(opts, status)
            assert result["scanned"]["files"] == ["valid.py"] and "diagnostics" not in result
            if operation != "callers":
                del opts["scope"]
            assert reason in call(dict(opts, file="binary.py"), "failed")["message"]

    check_budgets(root, call)
    check_outlines(root, call, search)


def check_roots(binary, parent):
    a, b = parent / "A", parent / "B with spaces"
    for root, name in ((a, "first"), (b, "second"), (b / "nested", "decoy")):
        write(root, "src/same.py", f"def {name}(): pass\n")
    args = dict(operation="definitions", file="src/same.py", kinds="function")

    def params(root):
        return dict(name="symbol_search", arguments=dict(args, projectRoot=str(root)))

    def found(data):
        assert data["status"] == "complete", data
        hit, = data["evidence"]["items"][0]["matches"]
        return hit["name"]

    with wire_session(binary, a, cwd=b / "nested") as (_, _, request):
        assert found(request("tools/call", params(a))["structuredContent"]) == "first"
        for invalid in (dict(args, projectRoot=str(b)), dict(args, workspaceId="ignored")):
            cli = subprocess.run([binary, "--workspace-root", a, "call", "symbol_search", "--args", "-"],
                                 input=json.dumps(invalid).encode(), capture_output=True, timeout=20)
            if "projectRoot" in invalid:
                assert cli.returncode == 0 and json.loads(cli.stdout)["status"] == "invalid"
            else:
                assert cli.returncode == 1 and not cli.stdout
        mismatch = request("tools/call", params(b))["structuredContent"]
        assert mismatch["status"] == "projectMismatch" and "evidence" not in mismatch and "scanned" not in mismatch
        for invalid in (dict(args), dict(args, projectRoot="."), dict(args, projectRoot=str(a / ".." / "B"))):
            reply = request("tools/call", dict(name="symbol_search", arguments=invalid))
            if "projectRoot" in invalid:
                assert reply["isError"] and "absolute projectRoot" in reply["content"][0]["text"], reply
            else:
                failure = reply["structuredContent"]
                assert failure["status"] == "invalid" and "projectRoot" in failure["message"]
            reply = request("tools/call", dict(name="symbol_search", arguments=dict(invalid, dryRun=True)))
            assert reply["structuredContent"]["status"] == "invalid", reply
        missing = a / "unopened"
        dry = dict(args, dryRun=True)
        reply = request("tools/call", dict(name="symbol_search", arguments=dict(dry, projectRoot=str(missing))))
        assert reply["structuredContent"]["status"] == "planned"
        for command in (["call", "symbol_search", "--args", "-"],
                        ["search", "definitions", "--file", args["file"], "--kind", "function", "--dry-run"]):
            output = subprocess.check_output([binary, "--workspace-root", missing, *command],
                                             input=json.dumps(dry).encode(), timeout=20)
            assert json.loads(output) == reply["structuredContent"]
        for root, expected in ((b, "second"), (a, "first")):
            output = subprocess.check_output([binary, "--workspace-root", root, "search", "definitions",
                                              "--file", "src/same.py", "--kind", "function"], cwd=b / "nested")
            assert found(json.loads(output)) == expected
        assert found(request("tools/call", params(a))["structuredContent"]) == "first"
    with wire_session(binary, parent, "--workspace-mode", "multi-project") as (send, receive, request):
        pending = {send("tools/call", params(a)): "first", send("tools/call", params(b)): "second"}
        while pending:
            response, _ = receive()
            assert found(response["result"]["structuredContent"]) == pending.pop(response["id"])
        write(parent, "build/src/same.py", "def ignored(): pass")
        denied = request("tools/call", params(parent / "build"))
        assert denied.get("isError"), denied
        assert request("tools/call", params(parent))["structuredContent"]["status"] == "projectMismatch"
        # Per-call selection never consumes a slot in the custom-query registry.
        for i in range(65):
            project = parent / f"ephemeral-{i}"
            write(project, "src/same.py", f"def answer_{i}(): pass\n")
            assert found(request("tools/call", params(project))["structuredContent"]) == f"answer_{i}"


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "project"
        workspace.mkdir()
        check_roots(exe, workspace.parent)
        with wire_session(exe, workspace.parent, "--workspace-mode", "multi-project") as session:
            check(exe, workspace, session[2])
        with wire_session(exe, workspace, "--max-batch-queries", "1") as (_, _, request):
            tool = next(t for t in request("tools/list", {})["tools"] if t["name"] == "symbol_search")
            assert "--max-batch-queries 1" in tool["description"]
            assert tool["inputSchema"]["properties"]["kinds"]["anyOf"][1]["maxItems"] == 1
            output = tool["outputSchema"]["properties"]
            assert output["plan"]["properties"]["kinds"]["maxItems"] == 1
            assert output["evidence"]["properties"]["items"]["maxItems"] == 1
            write(workspace, "inventory/api.py", "class Client:\n    def fetch(self): pass\n")
            args = dict(language="python", operation="definitions", projectRoot=str(workspace), scope=["inventory"])
            for kind, name in (("class", "Client"), ("function", "fetch")):
                preview = request("tools/call", dict(name="symbol_search", arguments=dict(args, kinds=kind, dryRun=True)))
                explicit = request("tools/call", dict(name="symbol_search", arguments=dict(args, kinds=kind)))
                data = explicit["structuredContent"]
                assert preview["structuredContent"]["plan"] == data["plan"]
                assert data["plan"]["kinds"] == [kind]
                item, = data["evidence"]["items"]
                assert [hit["name"] for hit in item["matches"]] == [name]
                cli = subprocess.check_output([exe, "--workspace-root", workspace, "--max-batch-queries", "1",
                                               "search", "definitions", "--language", "python", "--scope", "inventory",
                                               "--kind", kind], timeout=20)
                assert json.loads(cli) == data
            args["dryRun"] = True
            result = request("tools/call", dict(name="symbol_search", arguments=args))
            assert result["structuredContent"]["status"] == "invalid"

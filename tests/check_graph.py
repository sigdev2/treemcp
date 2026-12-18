"""Hand-labelled navigation fixtures through a persistent MCP server and independent CLI calls."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import wire_session, write


def span(source, expression, occurrence=0):
    data = source.encode()
    token = expression.encode()
    pos = -1
    for _ in range(occurrence + 1):
        pos = data.index(token, pos + 1)
    result = {}
    for key, offset in (("start", pos), ("end", pos + len(token))):
        result[key + "Byte"] = offset
        result[key + "Row"] = data.count(b"\n", 0, offset)
        result[key + "Column"] = offset - data.rfind(b"\n", 0, offset) - 1
    return result


def edges(graph, names, expected):
    assert [node["qualifiedName"] for node in graph["evidence"]["nodes"]] == names, graph
    assert graph["evidence"]["edges"] == [dict(caller=a, callee=b, spelling=spelling, range=location)
                              for a, b, spelling, location in expected], graph


def python_graph(root, call):
    main = """from pkg.left import left as go
import pkg.right as r
@trace
def début(obj, cb):
    go(); go(); r.right()
    obj.leaf(); cb(); unknown()
"""
    left = "from .leaf import leaf\ndef left(): return leaf()\n"
    right = "from pkg.leaf import leaf\ndef right(): return leaf()\n"
    leaf = "def leaf(): return leaf()\n"
    write(root, "main.py", main)
    write(root, "pkg/right.py", right)
    write(root, "pkg/leaf.py", leaf)
    write(root, "pkg/left.py", left)
    unrelated = "def leaf(): pass\ndef other(): leaf()\n"
    write(root, "pkg/unrelated.py", unrelated)
    write(root, "build/skip.py", left)
    write(root, "ignored.py", left)
    write(root, ".gitignore", "ignored.py\n")
    base = dict(language="python", file="main.py")
    item, = call(dict(base, operation="outline"))["evidence"]["entries"]
    assert item["range"]["startByte"] == main.encode().index(b"@trace")
    args = dict(base, target=item["qualifiedName"], startByte=item["range"]["startByte"],
                scope=[".", "pkg", "main.py"])
    direct = call(args)
    first = [(0, 1, "go", span(main, "go()")), (0, 1, "go", span(main, "go()", 1)),
             (0, 2, "r.right", span(main, "r.right()"))]
    edges(direct, ["début", "left", "right"], first)
    assert direct["plan"]["depth"] == 1 and direct["plan"]["operation"] == "callees"
    assert direct["evidence"]["nodes"][0] == dict(qualifiedName="début", path="main.py", range=item["range"])
    assert direct["status"] == "complete" and not direct.get("diagnostics") and not direct["evidence"]["ambiguous"]
    assert direct["evidence"]["unresolved"] == [
        dict(caller=direct["evidence"]["nodes"][0], spelling=name, reason=reason, range=span(main, name+"()"))
        for name, reason in [("obj.leaf", "dynamic"), ("cb", "shadowed"), ("unknown", "notFound")]]
    files = ["main.py", "pkg/leaf.py", "pkg/left.py", "pkg/right.py", "pkg/unrelated.py"]
    assert direct["scanned"] == dict(files=files, filesRead=5, treeBuilds=5, filesTruncated=False), direct
    out = call(dict(args, depth=8))
    edges(out, ["début", "left", "right", "leaf"], first + [
        (1, 3, "leaf", span(left, "leaf()")), (2, 3, "leaf", span(right, "leaf()")),
        (3, 3, "leaf", span(leaf, "leaf()", 1))])
    incoming = dict(language="python", file="pkg/leaf.py", target="leaf", operation="callers",
                    scope=["."], depth=8)
    result = call(incoming)
    edges(result, ["leaf", "left", "right", "début"], [
        (0, 0, "leaf", span(leaf, "leaf()", 1)), (1, 0, "leaf", span(left, "leaf()")),
        (2, 0, "leaf", span(right, "leaf()")), (3, 1, "go", span(main, "go()")),
        (3, 1, "go", span(main, "go()", 1)), (3, 2, "r.right", span(main, "r.right()"))])
    assert result["evidence"]["unresolved"] == direct["evidence"]["unresolved"][:1]
    for limit, expected in [({"maxNodes": 2}, first[:2]), ({"maxEdges": 1}, first[:1])]:
        partial = call(dict(args, **limit))
        assert partial["status"] == "clipped"
        edges(partial, ["début", "left"], expected)
    partial = call(dict(args, maxFiles=3))
    assert partial["scanned"]["files"] == files[:3] and partial["status"] == "partial"
    assert call(dict(args, scope=["."], maxFiles=3))["evidence"] == partial["evidence"]
    for filters in (dict(include=["pkg/left.py"]), dict(exclude=["pkg/right.py"]), dict(scope=["pkg/left.py"])):
        edges(call({**args, **filters}), ["début", "left"], first[:2])
    write(root, "via.py", "from pkg import left as mod\ndef caller(): mod.left()\n")
    via = call(dict(language="python", file="via.py", scope=["pkg"], target="caller"))
    assert via["evidence"]["edges"][0]["spelling"] == "mod.left" and via["evidence"]["nodes"][1]["path"] == "pkg/left.py"
    (root / "via.py").unlink()
    no_files = call(dict(args, scope=["absent"]))
    assert no_files["status"] == "partial" and no_files["diagnostics"] and not no_files["evidence"]["edges"]
    write(root, "pkg/left.py", "def left(): pass\n")
    (root / "pkg/right.py").unlink()
    changed = call(incoming)
    edges(changed, ["leaf"], [(0, 0, "leaf", span(leaf, "leaf()", 1))])
    assert changed["scanned"]["filesRead"] == 4
    write(root, "main.py", "\n" + main)
    call(args, "stale")
    write(root, "main.py", main.replace("début", "other"))
    call(args, "stale")
    (root / "main.py").unlink()
    call(args, "failed")
    for update in (dict(depth=0), dict(depth=9), dict(maxFiles=0), dict(maxNodes=513), dict(maxEdges=1025),
                   dict(startByte=-1), dict(operation="both"), dict(startByte=0.5), dict(file="../outside.py"),
                   dict(scope=["../"]), dict(language="ruby"), dict(extra=True)):
        call({**incoming, **update}, "invalid unsupported")
    nested = "def pick(): pass\ndef run():\n    def pick(): pass\n    pick()\ndef via():\n    pick = ref\n    pick()\n"
    write(root, "shadow.py", nested)
    args = dict(language="python", file="shadow.py", target="run")
    edges(call(args), ["run", "run.pick"], [(0, 1, "pick", span(nested, "pick()", 2))])
    shadow = call(dict(args, target="via"))
    assert not shadow["evidence"]["edges"] and shadow["evidence"]["unresolved"][0]["reason"] == "shadowed"
    write(root, "shadow.py", "def run(): (lambda: BODY_MARKER)()\n")
    indirect = call(args)
    assert indirect["evidence"]["unresolved"][0]["reason"] == "indirect" and "BODY_MARKER" not in json.dumps(indirect)


def cpp_graph(root, call):
    start = """namespace api {
void run(void (*target)()) {
    target(); (*target)(); ::api::target(); pick(1); item.run();
}
}
"""
    defs = "namespace api { void target(){ tail(); } void pick(int){} void pick(double){} }\n"
    tail = "namespace api { void tail(){} } namespace other { void target(){} }\n"
    write(root, "src/start.cpp", start)
    write(root, "src/defs.cpp", defs)
    write(root, "src/tail.cpp", tail)
    args = dict(language="cpp", file="src/start.cpp", target="api::run", scope=["src"], depth=3)
    graph = call(args)
    edges(graph, ["api::run", "api::target", "api::tail"], [
        (0, 1, "::api::target", span(start, "::api::target()")), (1, 2, "tail", span(defs, "tail()"))])
    assert graph["status"] == "complete"
    assert [(s["spelling"], s["reason"], s["range"]) for s in graph["evidence"]["unresolved"]] == [
        (name, why, span(start, name+"()", int(name == "(*target)"))) for name, why in [
            ("target", "shadowed"), ("(*target)", "indirect"), ("item.run", "dynamic")]]
    ambiguous, = graph["evidence"]["ambiguous"]
    assert ambiguous["spelling"] == "pick" and ambiguous["reason"] == "multipleDefinitions"
    assert ambiguous["range"] == span(start, "pick(1)") and not ambiguous["candidatesTruncated"]
    assert [c["range"] for c in ambiguous["candidates"]] == [span(defs, d) for d in ("void pick(int){}", "void pick(double){}")]
    incoming = dict(args, operation="callers", file="src/tail.cpp", target="api::tail")
    edges(call(incoming), ["api::tail", "api::target", "api::run"], [
        (1, 0, "tail", span(defs, "tail()")), (2, 1, "::api::target", span(start, "::api::target()"))])
    ambiguous_root = dict(incoming, file="src/defs.cpp", target="api::pick")
    call(ambiguous_root, "ambiguous")
    selected = call(dict(ambiguous_root, startByte=ambiguous["candidates"][1]["range"]["startByte"]))
    assert selected["evidence"]["ambiguous"] == [ambiguous] and not selected["evidence"]["edges"]
    assert selected["evidence"]["nodes"] == [ambiguous["candidates"][1]]
    write(root, "virtual.cpp", "class A { public: virtual void tick(){} void run(){ tick(); } };")
    virtual = call(dict(language="cpp", file="virtual.cpp", target="A::run"))
    assert not virtual["evidence"]["edges"] and virtual["evidence"]["unresolved"][0]["reason"] == "dynamic"
    write(root, "shared.h", "static int leaf(){return 1;}\nint run(){return leaf();}")
    for language in ("cpp", "c"):
        base = dict(language=language, file="shared.h")
        leaf, run = call(dict(base, operation="outline"))["evidence"]["entries"]
        assert leaf["kind"] == run["kind"] == "function"
        assert call(dict(base, target="run", startByte=run["range"]["startByte"]))["evidence"]["edges"][0]["callee"] == 1


def matrix(root, call):
    # Each grammar uses its own syntax, explicit root location and direct edge in both directions.
    cases = [
        ("c", "main.c", "int run(){return leaf();}", "lib.c", "int leaf(){return 7;}", "run", "leaf", "leaf"),
        ("rust", "main.rs", "fn run(){lib::leaf();}", "lib.rs", "pub fn leaf(){}", "run", "leaf", "lib::leaf"),
        ("javascript", "main.js", "import {leaf as get} from './lib'; export function run(){get()}",
         "lib.js", "export function leaf(){}", "run", "leaf", "get"),
        ("typescript", "main.ts", "import {leaf} from './lib'; class Box { run(): void {leaf()} }",
         "lib.ts", "export const leaf = (): number => 42;", "Box.run", "leaf", "leaf"),
        ("tsx", "main.tsx", "import {leaf} from './lib'; function Run(){return <div>{leaf()}</div>}",
         "lib.tsx", "export function leaf(){return <i/>}", "Run", "leaf", "leaf"),
        ("go", "main.go", "package a\nfunc (x *Box) Run(){leaf()}\n", "lib.go", "package a\nfunc leaf(){}\n",
         "Box.Run", "leaf", "leaf"),
        ("java", "Main.java", "package app; class Main { void run(){ Lib.leaf(); } }",
         "Lib.java", "package app; class Lib { static void leaf(){} }", "Main.run", "Lib.leaf", "Lib.leaf"),
    ]
    for language, path, source, other, body, fn, target, spelling in cases:
        write(root, path, source)
        write(root, other, body)
        for direction, src, name, second in [("callers", other, target, fn), ("callees", path, fn, target)]:
            args = dict(language=language, file=src)
            outline = call(dict(args, operation="outline"))
            item, = [e for e in outline["evidence"]["entries"] if e["kind"] == "function"]
            assert item["qualifiedName"] == name and "42" not in item["signature"], item
            assert outline["status"] == "complete" and not outline["hasSyntaxErrors"], outline
            if src == "lib.ts":
                assert item["signature"] == "leaf = (): number =>", item
            graph = call(dict(args, target=name, startByte=item["range"]["startByte"],
                                            operation=direction, scope=[path, other]))
            caller = int(direction == "callers")
            edges(graph, [name, second], [(caller, 1-caller, spelling, span(source, spelling+"()"))])
            assert graph["evidence"]["nodes"][0]["range"] == item["range"]
            assert graph["status"] == "complete" and not graph["unresolvedDispatch"]

    write(root, "lib.js", "function leaf(){}")
    private = call(dict(language="javascript", file="main.js", scope=["lib.js"], target="run"))
    assert not private["evidence"]["edges"] and private["evidence"]["unresolved"][0]["reason"] == "notFound"


def budgets(root, call):
    args = dict(language="python", file="many.py", target="start", maxEdges=1024)
    write(root, "many.py", "def start():\n" + ("    " + "x"*700 + "()\n")*500)
    large = call(args)
    assert large["status"] == "clipped" and 1 < len(large["evidence"]["unresolved"]) < 500
    assert call(args) == large
    write(root, "many.py", "def start(): pass\n" + "def f(): pass\n"*16384)
    bounded = call(dict(args, startByte=0))
    assert bounded["status"] == "partial" and "index" in bounded["limitsReached"]
    # Hit the byte cap well before the site count, without expanding a single edge.
    write(root, "many.py", "def start():\n" + ("    " + "x"*700 + "()\n")*5500)
    bounded = call(args)
    assert bounded["status"] == "partial" and bounded["limitsReached"] == ["index"]
    assert not bounded["absenceSupported"] and bounded == call(args)
    write(root, "many.py", "def start(): f()\n" + "def f(): pass\n"*9)
    overloads = call(args)
    assert overloads["clipped"] and overloads["evidence"]["ambiguous"][0]["candidatesTruncated"]
    assert len(overloads["evidence"]["ambiguous"][0]["candidates"]) == 8
    write(root, "many.py", "def start(): pass\nbroken = )\n")
    errors = call(args)
    assert errors["status"] == "partial" and errors["hasSyntaxErrors"] and errors["diagnostics"]


def check(program, root, request, sizes):
    def call(args, reject=None):
        args = dict(args)
        if args.setdefault("operation", "callees") != "outline" and "file" in args:
            args.setdefault("scope", args["file"])
        result = request("tools/call", dict(name="symbol_search", arguments=dict(args, projectRoot=str(root))))
        cli = subprocess.run([program, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                             input=json.dumps(args).encode(), capture_output=True, timeout=30)
        assert not result.get("isError") and cli.returncode == 0 and not cli.stderr, (args, result, cli)
        payload = result["content"][0]["text"].encode()
        assert payload + b"\n" == cli.stdout and json.loads(payload) == result["structuredContent"]
        assert sizes[-1] <= 1024 * 1024
        data = result["structuredContent"]
        if reject is not None:
            assert data["status"] in reject.split(), (args, data)
        else:
            assert data["status"] in ("complete", "empty", "partial", "clipped"), (args, data)
        return data

    languages = request("tools/call", {"name": "languages"})["structuredContent"]["languages"]
    assert len(languages) == 9 and all(set(lang["operations"]) >= {"outline", "callers", "callees"} for lang in languages)
    python_graph(root, call)
    cpp_graph(root, call)
    matrix(root, call)
    budgets(root, call)


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "project"
        workspace.mkdir()
        reply_sizes = []
        with wire_session(executable, workspace.parent, "--workspace-mode", "multi-project", reply_sizes=reply_sizes) as session:
            check(executable, workspace, session[2], reply_sizes)

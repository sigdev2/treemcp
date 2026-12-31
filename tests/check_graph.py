"""Hand-labelled navigation fixtures through a persistent MCP server and independent CLI calls."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import span, wire_session, write
from graph_cases import check_bindings
from impact_cases import changed_locations, frameworks, reverse_graph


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
    assert not direct.get("diagnostics") and not direct["evidence"]["ambiguous"]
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
        partial = call(dict(args, **limit), "clipped")
        assert partial["limitsReached"] == list(limit)
        edges(partial, ["début", "left"], expected)
    partial = call(dict(args, maxFiles=3), "partial")
    assert partial["scanned"]["files"] == files[:3] and partial["limitsReached"] == ["maxFiles"]
    assert call(dict(args, scope=["."], maxFiles=3), "partial")["evidence"] == partial["evidence"]
    for filters in (dict(include=["pkg/left.py"]), dict(exclude=["pkg/right.py"]), dict(scope=["pkg/left.py"])):
        edges(call({**args, **filters}), ["début", "left"], first[:2])
    write(root, "via.py", "from pkg import left as mod\ndef caller(): mod.left()\n")
    via = call(dict(language="python", file="via.py", scope=["pkg"], target="caller"))
    assert via["evidence"]["edges"][0]["spelling"] == "mod.left" and via["evidence"]["nodes"][1]["path"] == "pkg/left.py"
    (root / "via.py").unlink()
    no_files = call(dict(args, scope=["absent"]), "partial")
    assert no_files["diagnostics"][0]["path"] == "absent" and not no_files["evidence"]["edges"]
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
                   dict(startByte=-1), dict(startByte=0.5), dict(file="../outside.py"),
                   dict(scope=["../"]), dict(extra=True)):
        call({**incoming, **update}, "invalid")
    for update in (dict(operation="both"), dict(language="unknown")):
        call({**incoming, **update}, "unsupported")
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
    ambiguous_result = call(ambiguous_root, "ambiguous")
    assert ambiguous_result["scanned"]["filesRead"] == ambiguous_result["scanned"]["treeBuilds"] == 1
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
        ("c", "main.c", "int leaf(void); int run(void){return leaf();}", "lib.c", "int leaf(void){return 7;}",
         "run", "leaf", "leaf"),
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
        ("ruby", "main.rb", "require_relative 'lib'\ndef run; Lib.leaf(); end",
         "lib.rb", "class Lib\n def self.leaf(); 1; end\nend", "run", "Lib.leaf", "Lib.leaf"),
        ("kotlin", "client.kt", "package app\nimport svc.api.Api.leaf as go\nfun run() { go() }\n",
         "service.kt", "package svc.api\nobject Api { fun leaf() {} }\n", "run", "Api.leaf", "go"),
        ("kotlin", "client.kt", "package app\nimport svc.Api as A\nfun run() { A.leaf() }\n",
         "service.kt", "package svc\nclass Api { companion object { fun leaf() {} } }\n",
         "run", "Api.companion.leaf", "A.leaf"),
        ("kotlin", "client.kt", "package app\nimport svc.Api.leaf as go\nfun run() { go() }\n",
         "service.kt", "package svc\nclass Api { companion object Util { fun leaf() {} } }\n",
         "run", "Api.Util.leaf", "go"),
        ("csharp", "Main.cs", "using L = /* alias */ Api.Lib;\nclass Main { void run(){ L.leaf(); } }",
         "Lib.cs", "namespace Api { class Lib { static void leaf(){} } }", "Main.run", "Api.Lib.leaf", "L.leaf"),
        ("kotlin", "main.kt", "package a\nimport lib.leaf as get\nfun run() = get()",
         "lib.kt", "package lib\nfun leaf() = 1", "run", "leaf", "get"),
        ("swift", "main.swift", "func run() async { await leaf() }",
         "lib.swift", "func leaf() async {}", "run", "leaf", "leaf"),
        ("php", "main.php", "<?php namespace Front; use Lib\\{Box as B, Thing}; function run() { B::leaf(); }",
         "lib.php", "<?php namespace Lib; class Box { static function leaf() {} }",
         "Front.run", "Lib.Box.leaf", "B::leaf"),
        ("haskell", "Main.hs", "module Main where\nimport qualified Lib as L\nrun x = L.leaf()\n",
         "Lib.hs", "module Lib where\nleaf x = x\n", "run", "leaf", "L.leaf"),
        ("zig", "main.zig", 'const lib = @import("lib.zig"); pub fn run() void { lib.leaf(); }',
         "lib.zig", "pub fn leaf() void {}", "run", "leaf", "lib.leaf"),
        ("csharp", "Main.cs", "using L = Api.Lib;\nnamespace App; class Main { void run(){ L.leaf(); } }",
         "Lib.cs", "namespace Api { class Lib { static void leaf(){} } }", "App.Main.run", "Api.Lib.leaf", "L.leaf"),
    ]
    for language, path, source, other, body, fn, target, spelling in cases:
        write(root, path, source)
        write(root, other, body)
        for direction, src, name, second in [("callers", other, target, fn), ("callees", path, fn, target)]:
            args = dict(language=language, file=src)
            outline = call(dict(args, operation="outline"))
            item, = [e for e in outline["evidence"]["entries"] if e["kind"] == "function"]
            assert item["qualifiedName"] == name and "42" not in item["signature"], item
            if src == "lib.ts":
                assert item["signature"] == "leaf = (): number =>", item
            graph = call(dict(args, target=name, startByte=item["range"]["startByte"],
                              operation=direction, scope=[path, other]))
            caller = int(direction == "callers")
            edges(graph, [name, second], [(caller, 1-caller, spelling, span(source, spelling+"()"))])
            nodes = graph["evidence"]["nodes"]
            assert nodes[0]["range"] == item["range"]
            assert nodes[caller]["path"] == path and nodes[1-caller]["path"] == other
            assert not graph["unresolvedDispatch"] and not graph["evidence"]["unresolved"]
            assert not graph["evidence"]["ambiguous"] and graph["scanned"]["treeBuilds"] == 2

    write(root, "lib.js", "function leaf(){}")
    private = call(dict(language="javascript", file="main.js", scope=["lib.js"], target="run"))
    assert not private["evidence"]["edges"] and private["evidence"]["unresolved"][0]["reason"] == "notFound"


def dispatch_boundaries(root, call):
    # A second static function with the same spelling cannot receive local calls.
    source = "static int leaf(void){return 1;} int run(void){return leaf();}"
    write(root, "native/a.c", source)
    write(root, "native/b.c", source.replace("run", "other"))
    for operation, target, names, caller in (("callees", "run", ["run", "leaf"], 0),
                                             ("callers", "leaf", ["leaf", "run"], 1)):
        result = call(dict(file="native/a.c", scope="native", operation=operation, target=target))
        edges(result, names, [(caller, 1-caller, "leaf", span(source, "leaf()"))])
        assert [n["path"] for n in result["evidence"]["nodes"]] == ["native/a.c"] * 2
        assert not result["unresolvedDispatch"] and result["scanned"]["treeBuilds"] == 2

    source = "package app\nfunc run(){leaf(); obj.leaf()}\n"
    write(root, "pkggo/main.go", source)
    write(root, "pkggo/lib.go", "package app\nfunc leaf(){}\n")
    write(root, "pkggo/other.go", "package other\nfunc leaf(){}\n")
    write(root, "pkggo/sub/lib.go", "package app\nfunc leaf(){}\n")
    result = call(dict(file="pkggo/main.go", scope="pkggo", target="run"))
    edges(result, ["run", "leaf"], [(0, 1, "leaf", span(source, "leaf()"))])
    assert result["scanned"]["treeBuilds"] == 4 and result["evidence"]["nodes"][1]["path"] == "pkggo/lib.go"
    site, = result["evidence"]["unresolved"]
    assert (site["reason"], site["spelling"], site["range"]) == ("dynamic", "obj.leaf", span(source, "obj.leaf()"))

    source = ("class C {private void a(){} final void b(){} void c(){} "
              "void run(){a(); b(); c(); this.c();}}")
    write(root, "C.java", source)
    result = call(dict(file="C.java", target="C.run"))
    edges(result, ["C.run", "C.a", "C.b"], [
        (0, 1, "a", span(source, "a()", 1)), (0, 2, "b", span(source, "b()", 1))])
    assert [(s["spelling"], s["reason"], s["range"]) for s in result["evidence"]["unresolved"]] == [
        ("c", "dynamic", span(source, "c()", 1)), ("this.c", "dynamic", span(source, "this.c()"))]


def lookup_boundaries(root, call):
    def graph(file, source, target="run", operation="callees", status="complete", **opts):
        write(root, file, source)
        return call(dict(file=file, target=target, operation=operation, **opts), status)["evidence"]

    ruby = ("module Shop\n class Box\n def leaf(); end\n end\n class Box\n"
            " def run(x); leaf(); x.leaf(); send(:leaf); end\n end\nend")
    result = graph("reopen.rb", ruby)
    assert [n["qualifiedName"] for n in result["nodes"]] == ["Shop.Box.run", "Shop.Box.leaf"]
    assert [(c["spelling"], c["reason"]) for c in result["unresolved"]] == [
        ("x.leaf", "dynamic"), ("send", "dynamic")]
    assert result["edges"][0]["range"] == span(ruby, "leaf()", 1)
    both = "class A\n def self.leaf(); end\n def leaf(); end\n def run(); leaf(); A.leaf(); end\nend"
    result = graph("both.rb", both)
    assert [n["range"]["startRow"] for n in result["nodes"]] == [3, 2, 1], result
    assert [e["spelling"] for e in result["edges"]] == ["leaf", "A.leaf"]

    kotlin = ("class Box { companion object { fun leaf() { } } }\n"
              "fun run(x: Box?) { Box.leaf(); x?.leaf() }\n")
    result = graph("nullable.kt", kotlin)
    assert result["nodes"][1]["qualifiedName"] == "Box.companion.leaf", result
    assert len(result["edges"]) == 1 and result["unresolved"][0]["reason"] == "dynamic", result

    # The same Kotlin path can be supplied by different package/owner splits.
    write(root, "paths/method.kt", "package svc\nobject Box { fun leaf() {} }\n")
    write(root, "paths/top.kt", "package svc.Box\nfun leaf() {}\n")
    write(root, "paths/user.kt", "package client\nimport svc.Box.leaf as go\nfun run() { go() }\n")
    incoming = call(dict(operation="callers", file="paths/method.kt", target="Box.leaf", scope="paths"))
    ambiguous, = incoming["evidence"]["ambiguous"]
    assert not incoming["evidence"]["edges"] and ambiguous["spelling"] == "go"
    assert {c["path"] for c in ambiguous["candidates"]} == {"paths/top.kt", "paths/method.kt"}

    swift = ("func leaf() {}\nfunc run() async { let action = { leaf() }; await leaf() }\n")
    result = graph("closure.swift", swift)
    edge, = result["edges"]
    assert edge["range"] == span(swift, "leaf()", 2)

    php = ("<b><?php namespace Api; function leaf() {} class Box { function leaf() {} "
           "function run($obj) { $f = function() { leaf(); }; $f(); $obj->leaf(); leaf(); } } ?>")
    result = graph("view.php", php)
    assert [n["qualifiedName"] for n in result["nodes"]] == ["Api.Box.run", "Api.leaf"], result
    assert [c["reason"] for c in result["unresolved"]] == ["indirect", "dynamic"]
    assert result["edges"][0]["range"] == span(php, "leaf()", 4)
    for filename, source in [
        ("regions.php", "<?php namespace Api; class C { static function leaf() {} } "
         "namespace A; use Api\\C as X; function run(){ X::leaf(); } namespace B; function test(){ X::leaf(); }"),
        ("regions.cs", "namespace Api { class C { public static void leaf() {} } } "
         "namespace A { using X = Api.C; class Box { void run(){ X.leaf(); } } } "
         "namespace B { class Box { void test(){ X.leaf(); } } }"),
    ]:
        assert graph(filename, source)["nodes"][1]["qualifiedName"] == "Api.C.leaf"
        result = graph(filename, source, "test")
        assert not result["edges"] and result["unresolved"][0]["reason"] == "dynamic", result

    hs = ("module Demo where\nleaf x = x\nrun 0 = leaf 1\nrun x | x > 0 = let inc n = leaf n in inc x\n"
          "      | otherwise = local x\n  where local n = leaf n\na <+> b = a + b\nuse a b = a <+> b\n")
    result = graph("equations.hs", hs)
    assert [n["qualifiedName"] for n in result["nodes"]] == ["run", "leaf", "run.inc", "run.local"]
    assert result["nodes"][0]["range"] == span(hs, "run 0", last="where local n = leaf n")
    assert [e["range"] for e in result["edges"]] == [span(hs, s) for s in ("leaf 1", "inc x", "local x")]
    result = graph("equations.hs", hs, "use")
    assert result["edges"][0]["spelling"] == "<+>" and result["nodes"][1]["qualifiedName"] == "<+>"

    zig = ("fn leaf() void {}\nfn run(comptime T: type) void { const f = leaf; f(); leaf(); @panic(\"x\"); }"
           "\ntest \"smoke\" { leaf(); }")
    result = graph("indirect.zig", zig)
    assert [c["reason"] for c in result["unresolved"]] == ["shadowed"]
    assert [e["spelling"] for e in result["edges"]] == ["leaf"]
    assert len(graph("indirect.zig", zig, "leaf", "callers")["edges"]) == 1
    parameter = "fn leaf() void {}\nfn run(leaf: *const fn() void) void { leaf(); }"
    result = graph("parameter.zig", parameter)
    assert not result["edges"] and result["unresolved"][0]["reason"] == "shadowed", result

    first = "namespace A; partial class Box { static void leaf() {} async Task run() { await leaf(); } }"
    second = "namespace A { partial class Box { static void leaf(int n) {} } }"
    write(root, "Part2.cs", second)
    result = graph("Part1.cs", first, scope=["Part1.cs", "Part2.cs"])
    assert not result["edges"] and len(result["ambiguous"]) == 1, result
    assert {c["path"] for c in result["ambiguous"][0]["candidates"]} == {"Part1.cs", "Part2.cs"}
    local = "class Box { int run() { int leaf() => 7; return leaf(); } }"
    assert graph("local.cs", local)["nodes"][1]["qualifiedName"] == "Box.run.leaf"

    for file, source in [
        ("scope.js", "function leaf(){} function run(){ {const leaf=()=>{}; leaf();} leaf(); }"),
        ("scope.ts", "function leaf(){} function run(){try{}catch(e){const leaf=()=>{}; leaf();} leaf();}"),
        ("scope.rs", "fn leaf(){} fn run(){ if true { fn leaf(){} leaf(); } leaf(); }"),
    ]:
        result = graph(file, source)
        assert [n["range"]["startByte"] for n in result["nodes"][1:]] == [
            source.index("fn leaf", 10) if file.endswith(".rs") else source.index("leaf="), 0], result
        assert [e["callee"] for e in result["edges"]] == [1, 2]
        assert not result["ambiguous"] and not result["unresolved"]
    for source in ["with ctx as leaf:\n        leaf()", "try: pass\n    except Exception as leaf: leaf()"]:
        result = graph("binding.py", "def leaf(): pass\ndef run(ctx):\n    " + source + "\n")
        assert not result["edges"] and result["unresolved"][0]["reason"] == "shadowed", result
    for file, source in [
        ("binding.py", "def leaf():pass\ndef run(xs):\n    [leaf() for leaf in xs]\n    leaf()\n"),
        ("binding.js", "function leaf(){} function run(){try{}catch(leaf){leaf()} leaf()}"),
        ("binding.ts", "function leaf(){} function run(){ {let leaf=other; leaf()} leaf()}"),
    ]:
        result = graph(file, source)
        assert [e["range"]["startByte"] for e in result["edges"]] == [source.rindex("leaf()")], result
        assert [s["reason"] for s in result["unresolved"]] == ["shadowed"]
    source = "def leaf():pass\ndef run(): return [leaf() for leaf in leaf()]\n"
    result = graph("binding.py", source)
    assert result["edges"][0]["range"]["startByte"] == source.rindex("leaf()")
    assert [s["reason"] for s in result["unresolved"]] == ["shadowed"]
    source = "function leaf(){} function run(){ {let leaf=other; var f=()=>leaf()} f() }"
    assert graph("binding.js", source)["nodes"][1]["qualifiedName"] == "run.f"
    assert graph("binding.js", source, "run.f")["unresolved"][0]["reason"] == "shadowed"
    source = "fn leaf(){} fn run(){ let _cb = || leaf(); }"
    assert not graph("closure.rs", source, status="empty")["edges"]
    assert not graph("closure.rs", source, "leaf", "callers", "empty")["edges"]
    source = "function leaf(){} function run(){const f = function*(){yield leaf()}}"
    assert not graph("gen.js", source, status="empty")["edges"]
    result = graph("gen.js", source, "leaf", "callers")
    edge, = result["edges"]
    assert result["nodes"][edge["caller"]]["qualifiedName"] == "run.f"

    for file, source, target in [
        ("space.cpp", "namespace n {void leaf(){}} void run(){n :: leaf();}", "n::leaf"),
        ("space.cpp", "namespace n {void leaf(){}} void run(){n:: /* MARKER */ leaf();}", "n::leaf"),
        ("space.cpp", "namespace n {void leaf();} void n :: leaf(){} void run(){n::leaf();}", "n::leaf"),
        ("space.cpp", "namespace n {void leaf();} void ::n::leaf(){} void run(){n::leaf();}", "n::leaf"),
        ("space.py", "class C:\n    @staticmethod\n    def leaf(): pass\ndef run(): C . leaf()\n", "C.leaf"),
    ]:
        for name, op in [(target, "callers"), ("run", "callees")]:
            result = graph(file, source, name, op)
            edge, = result["edges"]
            assert result["nodes"][edge["callee"]]["qualifiedName"] == target
            assert "MARKER" not in json.dumps(result)
    for file, source, target in [
        ("factory.py", "class C:\n    def leaf(self):pass\ndef run():factory('MARKER').leaf()\n", "C.leaf"),
        ("factory.js", "class C {leaf(){}} function run(){factory('MARKER').leaf()}", "C.leaf"),
        ("factory.cpp", 'struct C {void leaf(){}}; void run(){factory("MARKER").leaf();}', "C::leaf"),
    ]:
        result = graph(file, source, target, "callers")
        assert not result["edges"] and "MARKER" not in json.dumps(result)
        assert [s["reason"] for s in result["unresolved"]] == ["dynamic"], result

    write(root, "script/lib.js", "export function leaf(){}")
    write(root, "script/lib.test.js", "export function leaf(){}")

    def imported(spec):
        return graph("script/main.js", f"import {{leaf}} from '{spec}'; function run(){{leaf()}}", scope="script")

    assert imported("./lib.test")["nodes"][1]["path"] == "script/lib.test.js"
    for file, connected in (("lib.test.js", True), ("lib.js", False)):
        incoming = call(dict(file="script/" + file, target="leaf", operation="callers", scope="script"),
                        "complete" if connected else "empty")
        assert bool(incoming["evidence"]["edges"]) == connected, incoming
    assert not imported("./lib.mjs")["edges"]
    write(root, "script/lib.mjs", "export function different(){}")
    uncertain = imported("./lib")
    assert not uncertain["edges"] and uncertain["unresolved"][0]["reason"] == "dynamic", uncertain
    write(root, "script/lib.mjs", "export function leaf(){}")
    assert imported("./lib.mjs")["nodes"][1]["path"] == "script/lib.mjs"
    assert imported("./lib.js")["nodes"][1]["path"] == "script/lib.js"
    assert imported("./lib")["ambiguous"]
    write(root, "typescript/lib.js.ts", "export function leaf(){}")
    explicit = graph("typescript/main.ts", "import {leaf} from './lib.js'; function run(){leaf()}", scope="typescript")
    assert not explicit["edges"] and explicit["unresolved"][0]["reason"] == "notFound"
    write(root, "pkg/__init__.py", "")
    write(root, "pkg/mod.py", "def leaf(): pass\n")
    for prefix in ("import pkg\nimport pkg.mod", "import pkg.mod\nimport pkg", "import pkg.mod"):
        result = graph("package.py", prefix + "\ndef run(): pkg.mod.leaf()\n", scope="pkg")
        assert result["nodes"][1]["path"] == "pkg/mod.py", result

    # The two imports must select different modules despite identical function names.
    write(root, "pkg/sub/mod.py", "def leaf(): pass\n")
    source = ("from . import mod\nfrom ..mod import leaf as outer\n"
              "def run(): mod.leaf(); outer()\n")
    result = graph("pkg/sub/main.py", source, scope="pkg")
    assert [(e["spelling"], result["nodes"][e["callee"]]["path"]) for e in result["edges"]] == [
        ("mod.leaf", "pkg/sub/mod.py"), ("outer", "pkg/mod.py")]
    for path, spelling in (("pkg/sub/mod.py", "mod.leaf"), ("pkg/mod.py", "outer")):
        incoming = call(dict(file=path, target="leaf", operation="callers", scope="pkg"))
        edges(incoming, ["leaf", "run"], [(1, 0, spelling, span(source, spelling + "()"))])

    write(root, "C.java", "class C {void /* MARKER */ f() {} void f(int n){}}")
    candidates = call(dict(file="C.java", target="f"), "ambiguous")["candidates"]
    assert [c["signature"] for c in candidates] == ["void f()", "void f(int n)"]
    result = graph("I.java", "interface I { default void leaf(){} default void run(){leaf();} }")
    assert not result["edges"] and result["unresolved"][0]["reason"] == "dynamic", result
    result = graph("E.java", "enum E { A; public static void leaf(){} static void run(){leaf();} }")
    assert result["nodes"][1]["qualifiedName"] == "E.leaf", result
    write(root, "overflow.py", "def run():pass\ndef " + "x"*1025 + "():pass\n")
    issue = call(dict(file="overflow.py", target="run"), "partial")
    assert issue["limitsReached"] == ["analysis"] and "1024" in issue["diagnostics"][0]["message"]
    result = graph("User.java", "record User(int id) { User {check();} static void check(){} }", "User.User")
    assert result["nodes"][1]["qualifiedName"] == "User.check", result


def declaration_scopes(root, call):
    def graph(file, target="run", operation="callees", **options):
        return call(dict(file=file, target=target, operation=operation, **options), "complete")["evidence"]

    def callees(result):
        return [(e["spelling"], result["nodes"][e["callee"]]["qualifiedName"]) for e in result["edges"]]

    def shadowed(result):
        assert not result["edges"] and [s["reason"] for s in result["unresolved"]] == ["shadowed"], result

    write(root, "inline.cpp", "struct A { void f() {}; void run() { f(); } };")
    assert callees(graph("inline.cpp", "A::run")) == callees(graph("inline.cpp", "A::f", "callers")) == [("f", "A::f")]
    write(root, "zig/main.zig", 'const lib = @import("/lib.zig"); pub fn run() void { lib.leaf(); }')
    write(root, "zig/lib.zig", "pub fn leaf() void {}")
    foreign = graph("zig/main.zig", scope="zig")
    assert not foreign["edges"] and foreign["unresolved"]
    for ext in ("js", "ts", "tsx"):
        file = "wrapped." + ext
        suffix = "" if ext == "js" else " satisfies Function"
        write(root, file, "const f = ((x) => x)" + suffix + "; function run(){ return f(1); }")
        assert callees(graph(file)) == callees(graph(file, "f", "callers")) == [("f", "f")]
        write(root, file, "function run(){ if (ready) { var f = ((function() {})); } f(); }")
        assert callees(graph(file)) == [("f", "run.f")]

    write(root, "guard.cpp", "void leaf(){}\nstruct C {\n#if 1\n#if 0\n#elif 0\n#else\n"
                             " void run(){leaf();}\n#endif\n#endif\n};\n")
    for target, operation in (("C::run", "callees"), ("leaf", "callers")):
        assert callees(graph("guard.cpp", target, operation)) == [("leaf", "leaf")]
    write(root, "ptr.cpp", "void leaf(){} struct C {void (*leaf)(); void run(){leaf(); ::leaf();}};")
    result = graph("ptr.cpp", "C::run")
    assert callees(result) == [("::leaf", "leaf")] and result["unresolved"][0]["reason"] == "shadowed", result
    assert callees(graph("ptr.cpp", "leaf", "callers")) == [("::leaf", "leaf")]

    for file in ("block.cpp", "block.c"):
        write(root, file, "typedef void (*Fn)(void); void leaf(){} void run(){ {leaf(); Fn leaf = 0; leaf();} leaf(); }")
        for result in [graph(file), graph(file, "leaf", "callers")]:
            assert callees(result) == [("leaf", "leaf")] * 2, result
            assert [s["reason"] for s in result["unresolved"]] == ["shadowed"]
        write(root, file, "void leaf(){} void run(){for(int leaf=0;leaf<3;++leaf){} leaf();}")
        assert callees(graph(file)) == [("leaf", "leaf")]

    write(root, "anon.cpp", "namespace {void leaf(){} void run(){leaf();}}")
    assert callees(graph("anon.cpp", "(anonymous)::run")) == [("leaf", "(anonymous)::leaf")]
    write(root, "anon.cpp", "namespace {void leaf(){}} void run(){leaf();}")
    write(root, "other.cpp", "void leaf(){} void run(){leaf();}")
    scope = ["anon.cpp", "other.cpp"]
    for result in (graph("anon.cpp"), graph("anon.cpp", scope=scope),
                   graph("anon.cpp", "leaf", "callers", scope=scope)):
        assert callees(result) == [("leaf", "(anonymous)::leaf")]
        assert all(node["path"] == "anon.cpp" for node in result["nodes"])
    assert callees(graph("other.cpp", scope=scope)) == [("leaf", "leaf")]
    write(root, "anon.cpp", "namespace n { namespace { namespace {void leaf(){}} void inside(){leaf();} } "
          "void run(){leaf();} } void outside(){n::leaf(); leaf();}")
    nested = "n::(anonymous)::(anonymous)::leaf"
    for target in ("n::run", "inside"):
        assert callees(graph("anon.cpp", target)) == [("leaf", nested)]
    assert callees(graph("anon.cpp", "outside", scope=scope)) == [("n::leaf", nested), ("leaf", "leaf")]
    write(root, "anon.cpp", "namespace {void leaf(){}} void leaf(){} void run(){leaf();}")
    assert graph("anon.cpp")["ambiguous"]
    write(root, "anon.cpp", "struct {void leaf(){}} obj; void run(){leaf();}")
    assert callees(graph("anon.cpp", scope=scope)) == [("leaf", "leaf")]
    write(root, "crate.rs", "fn leaf() {} mod inner {fn leaf() {} pub fn run() {crate::leaf(); leaf();}}")
    assert callees(graph("crate.rs", "inner::run")) == [("crate::leaf", "leaf"), ("leaf", "inner::leaf")]
    write(root, "generic.rs", "fn leaf<T>() {} fn run() { leaf::<i32>(); crate::leaf::<u8>(); obj.leaf::<u8>(); }")
    expected = [("leaf", "leaf"), ("crate::leaf", "leaf")]
    generic = graph("generic.rs")
    assert callees(generic) == callees(graph("generic.rs", "leaf", "callers")) == expected
    assert [s["reason"] for s in generic["unresolved"]] == ["dynamic"]
    write(root, "generic.rs", "fn leaf<T>() {} fn run(leaf: F) { leaf::<u8>(); }")
    shadowed(graph("generic.rs"))
    write(root, "pair.rs", "struct Pair;\nimpl Pair { fn left() { read(); } }\n"
                           "impl Pair { fn right() { write(); } }\nfn read() {} fn write() {}\n")
    assert callees(graph("pair.rs", "Pair::left")) == [("read", "read")]
    assert callees(graph("pair.rs", "Pair::right")) == [("write", "write")]

    for file, source, sep in [
        ("local.py", "def leaf():pass\ndef run():\n    class C:\n        @staticmethod\n"
                     "        def leaf():pass\n    C.leaf()\n    leaf()\n", "."),
        ("local.js", "function leaf(){} function run(){class C {static leaf(){}} C.leaf(); leaf()}", "."),
        ("local.rs", "fn leaf(){} fn run(){struct C; impl C {fn leaf(){}} C::leaf();leaf();}", "::"),
    ]:
        write(root, file, source)
        method = "C" + sep + "leaf"
        assert callees(graph(file)) == [(method, "run" + sep + method), ("leaf", "leaf")]
        assert callees(graph(file, "run" + sep + method, "callers")) == [(method, "run" + sep + method)]
        assert callees(graph(file, "leaf", "callers", startByte=0)) == [("leaf", "leaf")]

    for ext in ("js", "ts", "tsx"):
        file = "pattern." + ext
        write(root, file, "function leaf(){} {var leaf = other;} function run(){leaf()}")
        shadowed(graph(file))
        write(root, file, "function leaf(){} {let leaf = other;} function run(){leaf()}")
        assert callees(graph(file)) == [("leaf", "leaf")]
        write(root, file, "function leaf(){} function run({leaf}){leaf()}")
        shadowed(graph(file))
        write(root, file, "function leaf(){} function run(o){const {cb:leaf} = o; leaf()}")
        shadowed(graph(file))
        write(root, file, "function leaf(){} function run({leaf:other = leaf}){leaf()}")
        assert callees(graph(file)) == [("leaf", "leaf")]

    for ext in ("ts", "tsx"):
        file = "namespace." + ext
        write(root, file, "function leaf(){} namespace P {const leaf = other} "
                          "namespace N {function leaf(){} export function run(){leaf()}} "
                          "function outer(){N.run();leaf()}")
        assert callees(graph(file, "N.run")) == [("leaf", "N.leaf")]
        assert callees(graph(file, "outer")) == [("N.run", "N.run"), ("leaf", "leaf")]
        write(root, file, "namespace A.B { export function leaf(){} export function run(){leaf()} }")
        assert callees(graph(file, "A.B.run")) == [("leaf", "A.B.leaf")]

    for body in ("func run(){var a,leaf = leaf,func(){}; leaf(); _ = a}",
                 "type F func()\nfunc (leaf F) run(){leaf()}",
                 "func run()(leaf func()){leaf(); return}"):
        write(root, "bind.go", "package p\nfunc leaf(){}\n" + body + "\n")
        shadowed(graph("bind.go"))
    write(root, "bind.go", "package p\nfunc leaf()[]func(){return nil}\n"
                           "func run(){for _,leaf:=range leaf(){leaf()}; leaf()}\n")
    result = graph("bind.go")
    assert callees(result) == [("leaf", "leaf")] * 2 and result["unresolved"][0]["reason"] == "shadowed"

    write(root, "b.py", "def leaf():pass\n")
    write(root, "a.py", "from b import leaf\nclass leaf: pass\ndef run(): return leaf()\n")
    shadowed(graph("a.py", scope=["a.py", "b.py"]))
    write(root, "a.py", "def leaf(): pass\ndef run():\n    class leaf: pass\n    return leaf()\n")
    shadowed(graph("a.py"))
    write(root, "pkg/sub.py", "def work(): pass\n")
    write(root, "a.py", "import pkg.sub\nclass pkg:\n    class sub:\n        @staticmethod\n"
          "        def work(): pass\ndef run(): pkg.sub.work()\n")
    result = graph("a.py", scope=["a.py", "pkg/sub.py"])
    assert callees(result) == [("pkg.sub.work", "pkg.sub.work")] and result["nodes"][1]["path"] == "a.py"
    local, imported = "def leaf():pass\n", "from b import leaf\n"
    for prefix, target in ((local + imported, "b.py"), (imported + local, "a.py")):
        write(root, "a.py", prefix + "def run():leaf()\n")
        assert graph("a.py", scope=["a.py", "b.py"])["nodes"][1]["path"] == target
    for first, second in ((local, imported), (imported, local)):
        write(root, "a.py", first + "if flag:\n    " + second + "def run():leaf()\n")
        result = graph("a.py", scope=["a.py", "b.py"])
        assert not result["edges"] and result["unresolved"], result

    write(root, "X.java", "package /* docs */ a. /* part */ b; class X { static void run(){ Y.leaf(); } }")
    for package, connected in (("a.b", True), ("/* docs */ c.b", False), ("a./*" + "x" * 1024 + "*/b", True)):
        write(root, "Y.java", "package " + package + "; public class Y { public static void leaf(){} }")
        result = graph("X.java", scope=["X.java", "Y.java"])
        assert bool(result["edges"]) == connected and bool(result["unresolved"]) != connected, result
    write(root, "A.java", "class A {static void leaf(){} static void run(int leaf){leaf();}}")
    assert callees(graph("A.java")) == [("leaf", "A.leaf")]


def binding_cases(root, call):
    def graph(file, target="run", incoming=False, **options):
        return call(dict(file=file, target=target, operation="callers" if incoming else "callees", **options),
                    "complete")["evidence"]

    def links(result):
        return [(result["nodes"][edge["caller"]]["qualifiedName"], result["nodes"][edge["callee"]]["qualifiedName"])
                for edge in result["edges"]]

    def shadowed(result):
        assert not result["edges"] and [s["reason"] for s in result["unresolved"]] == ["shadowed"], result

    for ret in ("int", "int&", "int&&"):
        write(root, "ref.cpp", f"void leaf(){{}} {ret} run(void (*leaf)()){{static int n; leaf(); return ({ret})n;}}")
        shadowed(graph("ref.cpp"))
        shadowed(graph("ref.cpp", "leaf", True))
    write(root, "ctor.cpp", "void leaf(){} struct C {C() try {leaf();} catch(...){leaf();}};")
    for result in (graph("ctor.cpp", "C::C"), graph("ctor.cpp", "leaf", True)):
        assert links(result) == [("C::C", "leaf")] * 2
    write(root, "E.java", "enum E {A {public void run(){leaf();}}; public abstract void run(); static void leaf(){} }")
    assert links(graph("E.java", "E.A.run")) == [("E.A.run", "E.leaf")]
    for file, source, spelling in [("paren.c", "void leaf(void){} void run(void){ ((leaf))(); }", "((leaf))"),
                                   ("paren.py", "def leaf(): pass\ndef run(): (leaf)()\n", "(leaf)")]:
        write(root, file, source)
        for result in (graph(file), graph(file, "leaf", True)):
            assert links(result) == [("run", "leaf")]
            assert result["edges"][0]["spelling"] == spelling
            assert result["edges"][0]["range"] == span(source, spelling + "()")

    for ext in ("js", "ts", "tsx"):
        file = "exports/app." + ext
        lib = "exports/lib." + ext
        write(root, file, "import {foo as go} from './lib'; function run(){go()}")
        write(root, lib, "export default function foo(){} function work(){} export {work as foo};")
        assert links(graph(file, scope="exports")) == [("run", "work")]
        assert links(graph(lib, "work", True, scope="exports")) == [("run", "work")]
        write(root, lib, "export default function foo(){}")
        assert not graph(file, scope="exports")["edges"]
        write(root, lib, "function foo(){} export {foo};")
        assert links(graph(file, scope="exports")) == [("run", "foo")]
        write(root, lib, "function foo(){} export {foo} from './other';")
        assert not graph(file, scope="exports")["edges"]
        write(root, file, "function step(){} const run = function step(n){if(n)step(n-1)};")
        assert links(graph(file)) == [("run", "run")]
        write(root, file, "function step(){} const run = function step(step){step()};")
        shadowed(graph(file))
        write(root, file, "function step(){} const run = function* step(){yield step()};")
        assert links(graph(file)) == [("run", "run")]
        write(root, file, "function leaf(){} function run(xs){for(var leaf of xs){} leaf();}")
        shadowed(graph(file))
        write(root, file, "function leaf(){} function run(xs){for(const leaf of xs){leaf()} leaf();}")
        result = graph(file)
        assert links(result) == [("run", "leaf")] and len(result["unresolved"]) == 1

    for body in ("for leaf in fs {leaf();}", "if let Some(leaf) = f {leaf();}",
                 "while let Some(leaf) = f {leaf(); break;}", "match f {Some(leaf) => leaf(), None => ()};"):
        write(root, "patterns.rs", "fn leaf(){} fn run(fs: &[fn()], f: Option<fn()>) {" + body + "\nleaf();}")
        result = graph("patterns.rs")
        assert links(result) == [("run", "leaf")] and result["edges"][0]["range"]["startRow"] == 1
        assert [s["reason"] for s in result["unresolved"]] == ["shadowed"]
    write(root, "patterns.rs", "struct F { leaf: fn() -> bool } fn leaf() -> bool {false} fn run(f: Option<F>) {"
          "match f {Some(F {leaf}) if leaf() => leaf(), _ => leaf()};}")
    result = graph("patterns.rs")
    assert links(result) == [("run", "leaf")] and len(result["unresolved"]) == 2
    for pattern in ("{'f': leaf}", "C(key=leaf)", "[leaf, *_]", "C() as leaf"):
        write(root, "patterns.py", f"def leaf():pass\ndef run(x):\n    match x:\n        case {pattern}: leaf()\n")
        shadowed(graph("patterns.py"))
    write(root, "patterns.py", "def leaf():pass\ndef run(x):\n    match x:\n        case C(leaf=obj): leaf()\n")
    assert links(graph("patterns.py")) == [("run", "leaf")]


def php_absolute_calls(root, call):
    file = "php-calls/front.php"
    source = (r"<?php namespace Front; use Acme\Pkg\{Box as B, function build}; "
              r"use Other\Thing as Acme; function run(){ B::make(); build(); \Acme\Pkg\Box::make(); \Acme\Pkg\build(); }")
    write(root, file, source)
    write(root, "php-calls/pkg.php", r"<?php namespace Acme\Pkg; class Box { static function make() {} } function build() {}")
    args = dict(file=file, target="run", scope="php-calls")
    tokens = [r"B::make", "build", r"\Acme\Pkg\Box::make", r"\Acme\Pkg\build"]
    graph = call(args)
    edges(graph, ["Front.run", "Acme.Pkg.Box.make", "Acme.Pkg.build"],
          [(0, i % 2 + 1, token, span(source, token + "()")) for i, token in enumerate(tokens)])
    assert not graph["evidence"]["unresolved"]
    incoming = call(dict(args, operation="callers", file="php-calls/pkg.php", target="Acme.Pkg.Box.make"))
    edges(incoming, ["Acme.Pkg.Box.make", "Front.run"],
          [(1, 0, token, span(source, token + "()")) for token in tokens[::2]])

    # A missing namespace gives a lead by final name, never a confirmed edge.
    source = r"<?php namespace Front; function run(){ \Other\build(); \Other\skip(); }"
    write(root, file, source)
    outgoing = call(args)["evidence"]["unresolved"]
    incoming = call(dict(args, operation="callers", file="php-calls/pkg.php", target="Acme.Pkg.build"))
    edges(incoming, ["Acme.Pkg.build"], [])
    assert incoming["unresolvedDispatch"] and incoming["evidence"]["unresolved"] == outgoing[:1]
    assert outgoing[0]["spelling"] == r"\Other\build"


def php_namespaces(root, call):
    file = "php-names/client.php"
    lib = "php-names/library.php"
    args = dict(file=file, target="run", scope="php-names")
    write(root, lib, r"<?php namespace Lib { function work() {} class Box { static function go() {} } } "
          r"namespace { function F() {} function runit() {} }")
    source = (r"<?php namespace App; use function LIB\Work as runIt; use lib\BOX as B; "
              r"function f(){} function run(){ F(); runit(); b::GO(); }")
    write(root, file, source)
    edges(call(args), ["App.run", "App.f", "Lib.work", "Lib.Box.go"],
          [(0, 1, "F", span(source, "F()")), (0, 2, "runit", span(source, "runit()")),
           (0, 3, "b::GO", span(source, "b::GO()"))])
    edges(call(dict(args, operation="callers", target="App.f")), ["App.f", "App.run"],
          [(1, 0, "F", span(source, "F()"))])
    write(root, lib, r"<?php namespace Lib; function work() {} class Box { static function go() {} }")
    source = (r"<?php namespace Client\Nested; function run(){ Lib\work(); \Lib\work(); Lib\Box::go(); } "
              r"namespace Client; function work() {}")
    write(root, file, source)
    graph = call(args)
    edges(graph, ["Client.Nested.run", "Lib.work"], [(0, 1, r"\Lib\work", span(source, r"\Lib\work()"))])
    assert [s["spelling"] for s in graph["evidence"]["unresolved"]] == [r"Lib\work", r"Lib\Box::go"]
    incoming = call(dict(args, file=lib, target="Lib.work", operation="callers"))
    edges(incoming, ["Lib.work", "Client.Nested.run"], [(1, 0, r"\Lib\work", span(source, r"\Lib\work()"))])

    write(root, lib, r"<?php namespace Vendors; class Logger { static function write(){} } "
          r"function Logger(){} function logEvent(){}")
    source = (r"<?php namespace App; use Vendors\Logger as Log; function Log(){} "
              r"function run(){ Log(); Log::write(); }")
    write(root, file, source)
    edges(call(args), ["App.run", "App.Log", "Vendors.Logger.write"],
          [(0, 1, "Log", span(source, "Log()", 1)), (0, 2, "Log::write", span(source, "Log::write()"))])
    incoming = call(dict(args, target="App.Log", operation="callers"))
    edges(incoming, ["App.Log", "App.run"], [(1, 0, "Log", span(source, "Log()", 1))])

    # Function and class aliases can share a spelling, including in grouped imports.
    for imports in [r"use Vendors\{Logger as Log, function logEvent as Log};",
                    r"use Vendors\Logger as Log; use function Vendors\{logEvent as Log};",
                    r"use function Vendors\Logger, Vendors\logEvent as Log; use Vendors\Logger as Log;"]:
        source = "<?php namespace App { " + imports + " function run(){ Log(); Log::write(); } }"
        write(root, file, source)
        edges(call(args), ["App.run", "Vendors.logEvent", "Vendors.Logger.write"],
              [(0, 1, "Log", span(source, "Log()")), (0, 2, "Log::write", span(source, "Log::write()"))])

    write(root, lib, r"<?php function work(){}")
    source = (r"<?php namespace Client\Nested; class C { static function run(){ work(); namespace\work(); } } "
              r"namespace Client; function work(){}")
    write(root, file, source)
    graph = call(args)
    edges(graph, ["Client.Nested.C.run", "work"], [(0, 1, "work", span(source, "work()"))])
    assert graph["evidence"]["unresolved"][0]["spelling"] == r"namespace\work"

    body = r"function f (){} function run(){ f(); \f(); namespace\f(); }"
    for source in ["<?php " + body, "<?php namespace A { function f (){} } namespace { " + body + " }"]:
        write(root, file, source)
        graph = call(dict(args, scope=file))
        edges(graph, ["run", "f"], [(0, 1, spelling, span(source, spelling + "()"))
                                   for spelling in ["f", r"\f", r"namespace\f"]])

    # A class method and a namespaced function can share the same dotted display name.
    write(root, lib, r"<?php namespace Lib; class C { static function f(){} }")
    write(root, "php-names/function.php", r"<?php namespace Lib\C; function f(){}")
    write(root, file, r"<?php namespace App; use Lib as L; function run(){ L\C::f(); L\C\f(); }")
    result = call(args)["evidence"]
    assert [(e["spelling"], result["nodes"][e["callee"]]["path"]) for e in result["edges"]] == [
        (r"L\C::f", lib), (r"L\C\f", "php-names/function.php")]


def python_rebinding(root, call):
    file = "rebind.py"
    args = dict(file=file, target="run", scope=[file, "other.py", "pkg/sub.py", "pkg/alt.py"])
    write(root, "pkg/sub.py", "def work(): pass\n")
    write(root, "pkg/alt.py", "def other(): pass\n")
    write(root, "other.py", "class pkg:\n    class sub:\n        @staticmethod\n        def work(): pass\n")
    source = "import pkg.sub\nfrom other import pkg\ndef run(): pkg.sub.work()\n"
    write(root, file, source)
    site = span(source, "pkg.sub.work()")
    edges(call(args), ["run", "pkg.sub.work"], [(0, 1, "pkg.sub.work", site)])
    incoming = dict(args, operation="callers", file="other.py", target="pkg.sub.work")
    edges(call(incoming), ["pkg.sub.work", "run"], [(1, 0, "pkg.sub.work", site)])
    call(dict(incoming, file="pkg/sub.py", target="work"), "empty")

    for prefix in ["import pkg.sub\nimport pkg.alt", "from other import pkg\nimport pkg.alt\nimport pkg.sub"]:
        write(root, file, prefix + "\ndef run(): pkg.sub.work(); pkg.alt.other()\n")
        result = call(args)["evidence"]
        assert [n["path"] for n in result["nodes"]] == [file, "pkg/sub.py", "pkg/alt.py"]
    for replacement in ["if flag:\n    from other import pkg", "if flag:\n    def pkg(): pass",
                        "def pkg(): pass"]:
        write(root, file, "import pkg.sub\n" + replacement + "\ndef run(): pkg.sub.work()\n")
        graph = call(args)["evidence"]
        assert not graph["edges"] and graph["unresolved"], graph
    write(root, file, "import pkg.sub\ndef run():\n    def pkg(): pass\n    pkg.sub.work()\n")
    assert call(args)["evidence"]["unresolved"]

    # A later unconditional import settles an earlier conflict in either direction.
    for last, target in [("import pkg.sub", "pkg/sub.py"), ("from other import pkg", "other.py")]:
        prefix = "import pkg.sub\nif flag:\n    from other import pkg\n"
        write(root, file, prefix + last + "\ndef run(): pkg.sub.work()\n")
        result = call(args)["evidence"]
        assert [n["path"] for n in result["nodes"]] == [file, target], result

    # Loading the submodule replaces a package attribute of the same name.
    write(root, "pkg/__init__.py", "def sub(): pass\n")
    write(root, file, "import pkg.sub\ndef run(): pkg.sub()\n")
    graph = call(dict(args, scope=args["scope"] + ["pkg/__init__.py"]))["evidence"]
    assert not graph["edges"] and graph["unresolved"], graph


def python_local_imports(root, call):
    file, one, two = "test_imports.py", "one.py", "two.py"
    for provider in (one, two):
        write(root, provider, "def f(): pass\n")
    args = dict(file=file, scope=[file, one, two], target="test_example")

    def targets(data):
        return [(data["nodes"][e["callee"]]["path"], e["range"]["startRow"]) for e in data["edges"]]

    for statement, expr in [("import {} as mod", "mod.f()"), ("from {} import f as go", "go()")]:
        body = "".join(f"    {statement.format(name)}\n    {expr}\n" for name in ["one", "two", "one"])
        write(root, file, "def test_example():\n" + body)
        data = call(args)["evidence"]
        assert targets(data) == [(one, 2), (two, 4), (one, 6)], data
        for provider, rows in [(one, [2, 6]), (two, [4])]:
            incoming = dict(args, file=provider, operation="callers", target="f")
            assert targets(call(incoming)["evidence"]) == [(provider, row) for row in rows]
            tests = call(dict(incoming, operation="tests"))["evidence"]
            test, = tests["tests"]
            assert tests["nodes"][test["node"]]["qualifiedName"] == "test_example"

    # A later module import is visible at execution time. A later local import
    # makes the name local, but cannot resolve calls before that import.
    write(root, file, "def test_example(): mod.f()\nimport one as mod\n")
    assert targets(call(args)["evidence"]) == [(one, 0)]
    write(root, file, "import one as mod\ndef test_example():\n    mod.f()\n    import two as mod\n    mod.f()\n")
    data = call(args)["evidence"]
    assert targets(data) == [(two, 4)] and len(data["unresolved"]) == 1
    write(root, file, "def test_example():\n    import one as mod\n    mod.f()\n    def inner(): mod.f()\n"
          "    if flag: import two as mod\n    mod.f()\n    import two as mod\n    mod.f()\n")
    data = call(args)["evidence"]
    assert targets(data) == [(one, 2), (two, 7)] and len(data["unresolved"]) == 1
    closure = call(dict(args, target="inner"))["evidence"]
    assert not closure["edges"] and closure["unresolved"][0]["reason"] == "dynamic"
    write(root, file, "def test_example():\n    from one import f\n    f()\n    def f(): pass\n    f()\n"
          "    from two import f\n    f()\n")
    assert targets(call(args)["evidence"]) == [(one, 2), (file, 4), (two, 6)]
    write(root, file, "def test_example():\n    import one as mod\n    mod.f()\n    class mod:\n"
          "        @staticmethod\n        def f(): pass\n    mod.f()\n    import two as mod\n    mod.f()\n")
    assert targets(call(args)["evidence"]) == [(one, 2), (file, 6), (two, 8)]
    write(root, file, "def test_example():\n    import pkg\n    pkg.sub.work()\n    import pkg.sub\n"
          "    pkg.sub.work()\n    import pkg.alt\n    pkg.sub.work()\n    pkg.alt.other()\n")
    write(root, "pkg/sub.py", "def work(): pass\n")
    write(root, "pkg/alt.py", "def other(): pass\n")
    data = call(dict(args, scope=[file, "pkg/sub.py", "pkg/alt.py"]))["evidence"]
    assert targets(data) == [("pkg/sub.py", 4), ("pkg/sub.py", 6), ("pkg/alt.py", 7)]
    assert len(data["unresolved"]) == 1


def module_keys(root, call):
    for ext, provider, consumer, target, qualified, paths in [
        ("cs", "namespace Api /* package */ . Lib; public class Box { public static void Go(){} }",
         "using T = %s; class Main { static void Run(){ T.Go(); } }", "Main.Run", "Api.Lib.Box.Go",
         ["Api.Lib.Box", "Api . Lib . Box", "Api /* note */ . Lib. /* name */ Box"]),
        ("kt", "package demo . api\nfun foo() = 1\n", "import %s\nfun run() = foo()\n", "run", "foo",
         ["demo.api.foo", "demo . api . foo", "demo /* note */ . api . foo"]),
        ("kt", "package demo.`my api`\nfun `my fn`() = 1\n", "import %s as go\nfun run() = go()\n",
         "run", "`my fn`", ["demo . `my api` . `my fn`"]),
    ]:
        file, other = "dotted/main." + ext, "dotted/lib." + ext
        write(root, other, provider)
        for path in paths:
            source = consumer % path
            write(root, file, source)
            args = dict(file=file, scope=[file, other])
            site, = call(dict(args, operation="dependencies"))["evidence"]["imports"]
            assert site["spelling"] == path and site["range"] == span(source, path), site
            assert site.get("destination") == other, site
            graph = call(dict(args, target=target))["evidence"]
            edge, = graph["edges"]
            node = graph["nodes"][edge["callee"]]
            assert node["path"] == other and node["qualifiedName"] == qualified, graph

    for ext, source, provider, name, spelling in [
        ("rs", "mod __init__; fn run(){ __init__::other(); }", "pub fn other(){}", "__init__", "__init__::other"),
        ("zig", 'const lib = @import("lib.zig"); pub fn run() void { lib.leaf(); }',
         "pub fn leaf() void {}", "lib", "lib.leaf"),
    ]:
        file = "keys/main." + ext
        destination = "keys/" + name + "." + ext
        write(root, file, source)
        write(root, destination, provider)
        if ext == "zig":
            write(root, "keys/lib/__init__.zig", provider)
        args = dict(file=file, scope="keys")
        site, = call(dict(args, operation="dependencies"))["evidence"]["imports"]
        assert site["destination"] == destination
        graph = call(dict(args, target="run"))["evidence"]
        edge, = graph["edges"]
        assert edge["spelling"] == spelling and graph["nodes"][edge["callee"]]["path"] == destination


def python_import_boundary(root, call):
    write(root, "provider.py", "def fetch(): pass\n")
    file = "nested/client.py"
    for origin, spelling in [("...provider import fetch", "fetch"), ("... import provider", "provider.fetch"),
                             ("....provider import fetch as get", "get")]:
        source = f"from {origin}\ndef run(): {spelling}()\n"
        write(root, file, source)
        outgoing = call(dict(file=file, target="run", scope="provider.py"))
        edges(outgoing, ["run"], [])
        site, = outgoing["evidence"]["unresolved"]
        assert site["spelling"] == spelling and site["range"] == span(source, spelling + "()")
        incoming = call(dict(operation="callers", file="provider.py", target="fetch", scope=file),
                        "complete" if spelling.endswith("fetch") else "empty")
        edges(incoming, ["fetch"], [])
    # Ascending exactly to the project root is allowed, including a dot-only origin.
    for origin, spelling in [("..provider import fetch", "fetch"), (".. import provider", "provider.fetch")]:
        source = f"from {origin}\ndef run(): {spelling}()\n"
        write(root, file, source)
        edges(call(dict(file=file, target="run", scope="provider.py")), ["run", "fetch"],
              [(0, 1, spelling, span(source, spelling + "()"))])

    library = "pkg/data.py"
    write(root, library, "def fetch(): pass\n")
    for statement, spelling in [("from pkg . data import fetch as f", "f"),
                                ("from . . pkg . data import fetch as f", "f"),
                                ("import pkg . data", "pkg.data.fetch"),
                                ("import pkg . \\\n    data as lib", "lib.fetch")]:
        source = f"{statement}\ndef run(): {spelling}()\n"
        write(root, file, source)
        site = span(source, spelling + "()")
        edges(call(dict(file=file, target="run", scope=library)), ["run", "fetch"], [(0, 1, spelling, site)])
        incoming = call(dict(operation="callers", file=library, target="fetch", scope=file))
        edges(incoming, ["fetch", "run"], [(1, 0, spelling, site)])


def initializer_visibility(root, call):
    cases = [
        ("rs", "fn leaf() -> fn() { || {} }\nfn run() {", "let leaf = leaf();"),
        ("rs", "fn leaf() -> (fn(),) { (|| {},) }\nfn run() {", "let (leaf,) = leaf();"),
        ("go", "package demo\nfunc leaf() func() {return func(){}}\nfunc run() {", "leaf := leaf();"),
        ("go", "package demo\nfunc leaf() func() {return func(){}}\nfunc run() {", "var leaf = leaf();"),
        ("go", "package demo\nfunc leaf() (int, func()) {return 0, func(){}}\nfunc run() {", "_, leaf := leaf();"),
        ("go", "package demo\nfunc leaf() (int, func()) {return 0, func(){}}\nfunc run() {", "var _, leaf = leaf();"),
    ]
    for ext, prefix, declaration in cases:
        file = "initializer." + ext
        source = prefix + "\nleaf();\n" + declaration + "\nleaf();\n}\n"
        write(root, file, source)
        for operation, target in [("callees", "run"), ("callers", "leaf")]:
            graph = call(dict(operation=operation, file=file, target=target))
            a, b = (0, 1) if operation == "callees" else (1, 0)
            names = ["run", "leaf"] if operation == "callees" else ["leaf", "run"]
            edges(graph, names, [(a, b, "leaf", span(source, "leaf()", i)) for i in (1, 2)])
            site, = graph["evidence"]["unresolved"]
            assert site["reason"] == "shadowed" and site["range"] == span(source, "leaf()", 3)


def conversion_operator(root, call):
    file = "conversion.cpp"
    source = ("namespace lib { struct Value {}; }\nlib::Value make() { return {}; }\n"
              "struct S { operator lib::Value() const { return make(); } };\n")
    write(root, file, source)
    name = "operator lib::Value"
    qualified = "S::" + name
    methods = dict(operation="definitions", file=file, kinds=["method"], details=True)
    method, = call(methods)["evidence"]["items"][0]["matches"]
    assert (method["name"], method["qualifiedName"]) == (name, qualified)
    assert call(dict(operation="source", file=file, target=name))["evidence"]["source"]["qualifiedName"] == qualified
    for selector in (dict(target=name), dict(target=qualified), dict(target=name, signature=method["signature"]),
                     dict(target=name, startByte=method["declarationRange"]["startByte"])):
        edges(call(dict(file=file, **selector)), [qualified, "make"], [(0, 1, "make", span(source, "make()", 1))])
    call(dict(file=file, target="Value"), "stale")
    impact = call(dict(operation="callers", impact=True, scope=file, changes=[dict(file=file, target=name)]), "empty")
    assert impact["evidence"]["changes"] == [dict(status="mapped", node=0)]
    assert impact["evidence"]["nodes"][0]["qualifiedName"] == qualified

    # A static member hides the global function inside the conversion body.
    source = source.replace("struct S {", "struct S { static lib::Value make() { return {}; }")
    write(root, file, source)
    edges(call(dict(file=file, target=name)), [qualified, "S::make"], [(0, 1, "make", span(source, "make()", 2))])

    # Only the qualified spelling normalizes spaces around scope separators.
    source = ("namespace lib { struct Value {}; }\n"
              "struct S { static lib::Value make() { return {}; } operator lib::Value() const; };\n"
              "S :: operator lib :: Value() const { return make(); }\n")
    write(root, file, source)
    local = "operator lib :: Value"
    matches = call(dict(methods, owner="S", name=local))
    method, = matches["evidence"]["items"][0]["matches"]
    assert (method["name"], method["qualifiedName"]) == (local, qualified)
    for target in (local, qualified):
        selected = call(dict(operation="source", file=file, target=target))
        assert selected["evidence"]["source"]["qualifiedName"] == qualified
        edges(call(dict(file=file, target=target)), [qualified, "S::make"], [(0, 1, "make", span(source, "make()", 1))])


def import_bindings(root, call):
    write(root, "__init__.py", "from . import helpers\ndef run(): helpers.leaf()\n")
    write(root, "helpers.py", "def leaf(): pass\n")
    direct = call(dict(file="__init__.py", target="run", scope="helpers.py"))
    assert direct["evidence"]["nodes"][1]["path"] == "helpers.py"
    assert [e["spelling"] for e in direct["evidence"]["edges"]] == ["helpers.leaf"]
    package = write(root, "ops/__init__.py", "def add(x, y): return x + y\n")
    write(root, "ops/other.py", "def add(x, y): return x - y\n")
    write(root, "ops/test_other.py", "from ops.other import add\ndef test_other(): add(3, 2)\n")
    source = "from ops import add as plus\ndef test_sum(): plus(1, 2)\n"
    alias = write(root, "ops/test_alias.py", source)
    normal = "from ops import add\ndef test_unrelated(): pass\ndef test_check(): add(1, 2)\n"
    direct = write(root, "ops/test_ops.py", normal)
    query = dict(operation="callers", file="ops/__init__.py", scope="ops", target="add")
    result = call(query)
    edges(result, ["add", "test_sum", "test_check"], [(1, 0, "plus", span(source, "plus(1, 2)")),
                                                      (2, 0, "add", span(normal, "add(1, 2)"))])
    assert [n["path"] for n in result["evidence"]["nodes"]] == [query["file"], "ops/test_alias.py", "ops/test_ops.py"]
    # Repeat in the same session after rebinding the alias and removing the last caller.
    alias.write_bytes(source.replace("from ops import", "from ops.other import").encode())
    edges(call(query), ["add", "test_check"], [(1, 0, "add", span(normal, "add(1, 2)"))])
    direct.unlink()
    edges(call(query, "empty"), ["add"], [])
    package.write_bytes(b"def total(x, y): return x + y\n")
    assert call(query, "stale")["next"] == "refreshTarget"
    edges(call(dict(query, target="total"), "empty"), ["total"], [])

    for ext in ("js", "ts", "tsx"):
        lib, app = "modules/lib." + ext, "modules/app." + ext
        write(root, lib, "export function hidden(){} export function real(){} export function type(){}")
        outgoing = dict(file=app, target="run", scope="modules")
        incoming = dict(operation="callers", file=lib, target="hidden", scope="modules")
        source = "import './lib'; function run(){hidden()}"
        write(root, app, source)
        result = call(outgoing)
        edges(result, ["run"], [])
        assert result["evidence"]["unresolved"][0]["spelling"] == "hidden"
        if ext == "js":
            continue

        # A type-only name used as a value during editing cannot prove a call.
        for clause in ("type {hidden}", "{type hidden}"):
            source = f"import {clause} from './lib'; function run(){{hidden()}}"
            write(root, app, source)
            for query, target in ((outgoing, "run"), (incoming, "hidden")):
                result = call(query)
                edges(result, [target], [])
                site, = result["evidence"]["unresolved"]
                assert site["spelling"] == "hidden" and site["range"] == span(source, "hidden()")
                assert result["unresolvedDispatch"] and not result["evidence"]["ambiguous"]

        source = "import {type hidden as go, real} from './lib'; function run(){go(); real()}"
        write(root, app, source)
        result = call(outgoing)
        edges(result, ["run", "real"], [(0, 1, "real", span(source, "real()"))])
        site, = result["evidence"]["unresolved"]
        assert site["spelling"] == "go" and site["range"] == span(source, "go()")
        edges(call(incoming, "empty"), ["hidden"], [])
        edges(call(dict(incoming, target="real")), ["real", "run"], [(1, 0, "real", span(source, "real()"))])

        # An identifier spelled 'type' is a valid value import.
        source = "import {type as go} from './lib'; function run(){go()}"
        write(root, app, source)
        edges(call(outgoing), ["run", "type"], [(0, 1, "go", span(source, "go()"))])


def accessors(root, call):
    for file, source in [
        ("prop.py", "class Box:\n    @property\n    def value(self): return load()\n"
                    "    @value.setter\n    def value(self, v): save(v)\n"),
        ("prop.js", "class Box { get value() { return load(); } set value(v) { save(v); } }"),
    ]:
        write(root, file, source)
        query = dict(file=file, target="Box.value")
        choices = call(query, "ambiguous")["candidates"]
        assert len(choices) == 2
        for choice, spelling in zip(choices, ["load", "save"]):
            result = call(dict(query, startByte=choice["startByte"]))
            node, = result["evidence"]["nodes"]
            assert node["range"]["startByte"] == choice["startByte"] and node["qualifiedName"] == query["target"]
            site, = result["evidence"]["unresolved"]
            assert site["spelling"] == spelling and node["range"]["startByte"] < site["range"]["startByte"]


def budgets(root, call):
    write(root, "wide.py", "".join(f"class T{i}: pass\n" for i in range(1600)) + "def run(): pass\n")
    wide = dict(file="wide.py", target="run")
    assert call(dict(wide, signature="def run():"), "empty")["evidence"] == call(wide, "empty")["evidence"]
    call(dict(wide, signature="def run(x):"), "stale")
    write(root, "wide.py", "def run(x='" + "a" * 2100 + "'): pass\n")
    clipped = call(dict(wide, signature="def run():"), "partial")
    assert clipped["clipped"] and clipped["limitsReached"] == ["maxSignatureBytes"]
    assert clipped["next"] == "reportPartial"
    write(root, "wide.py", "".join(f"def run(x={i}): pass\n" for i in range(10)))
    options = call(wide, "ambiguous")
    assert options["clipped"] and options["limitsReached"] == ["candidates"] and len(options["candidates"]) == 8
    args = dict(language="python", file="many.py", target="start", maxEdges=1024)
    write(root, "many.py", "def start():\n" + ("    " + "x"*700 + "()\n")*500)
    large = call(args, "clipped")
    assert large["limitsReached"] == ["graphOutput"] and 1 < len(large["evidence"]["unresolved"]) < 500
    assert call(args, "clipped") == large
    one = call(dict(args, maxEdges=1), "clipped")
    assert one["limitsReached"] == ["maxEdges"]
    assert one["evidence"]["unresolved"] == large["evidence"]["unresolved"][:1]

    # Filling the byte budget between a new node and its edge must not leave
    # an orphan node. Both count limits are above the full uncut graph size.
    names = ["f" + "x"*600 + str(i) for i in range(200)]
    write(root, "many.py", "def start():\n" + "".join(f"    {name}()\n" for name in names) +
          "".join(f"def {name}():pass\n" for name in names))
    graph = call(dict(args, maxNodes=512), "clipped")
    links = graph["evidence"]["edges"]
    assert graph["limitsReached"] == ["graphOutput"] and 0 < len(links) < len(names)
    assert [n["qualifiedName"] for n in graph["evidence"]["nodes"]] == ["start", *names[:len(links)]]
    for i, link in enumerate(links):
        assert (link["caller"], link["callee"], link["spelling"]) == (0, i+1, names[i])
    write(root, "many.py", "def start(): pass\n" + "def f(): pass\n"*16384)
    bounded = call(dict(args, startByte=0), "partial")
    assert "index" in bounded["limitsReached"]
    # Hit the byte cap well before the site count, without expanding a single edge.
    write(root, "many.py", "def start():\n" + ("    " + "x"*700 + "()\n")*5500)
    bounded = call(args, "partial")
    assert bounded["limitsReached"] == ["index"] and bounded == call(args, "partial")
    # Local import history shares the graph budget even with just one alias and no calls.
    imports = "".join("    import " + "x"*700 + str(i) + " as mod\n" for i in range(5300))
    write(root, "many.py", "def start():\n" + imports)
    assert call(args, "partial")["limitsReached"] == ["index"]
    write(root, "many.py", "def start(): f()\n" + "def f(): pass\n"*9)
    overloads = call(args, "clipped")
    assert overloads["evidence"]["ambiguous"][0]["candidatesTruncated"]
    assert len(overloads["evidence"]["ambiguous"][0]["candidates"]) == 8
    write(root, "many.py", "def start(): pass\nbroken = )\n")
    errors = call(args, "partial")
    assert errors["hasSyntaxErrors"] and errors["diagnostics"]
    for spelling in ("x"*1025, "x"*512 + "." + "y"*512):
        write(root, "many.py", "def start(): " + spelling + "()\n")
        oversized = call(args, "partial")
        assert oversized["limitsReached"] == ["analysis"] and not oversized["hasSyntaxErrors"]
        assert "1024" in oversized["diagnostics"][0]["message"]


def check(program, root, request, sizes):
    def call(args, status="complete"):
        args = dict(args)
        if args.setdefault("operation", "callees") in ("callees", "callers", "tests") and "file" in args:
            args.setdefault("scope", args["file"])
        result = request("tools/call", dict(name="symbol_search", arguments=dict(args, projectRoot=str(root))))
        cli = subprocess.run([program, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                             input=json.dumps(args).encode(), capture_output=True, timeout=30)
        assert not result.get("isError") and cli.returncode == 0 and not cli.stderr, (args, result, cli)
        payload = result["content"][0]["text"].encode()
        assert payload + b"\n" == cli.stdout and json.loads(payload) == result["structuredContent"]
        assert sizes[-1] <= 1024 * 1024
        data = result["structuredContent"]
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (args, data)
        if status in ("complete", "empty", "clipped"):
            assert data["clipped"] == (status == "clipped") and not data["hasSyntaxErrors"], (args, data)
        return data

    python_graph(root, call)
    cpp_graph(root, call)
    matrix(root, call)
    dispatch_boundaries(root, call)
    lookup_boundaries(root, call)
    declaration_scopes(root, call)
    binding_cases(root, call)
    check_bindings(root, call)
    php_absolute_calls(root, call)
    php_namespaces(root, call)
    python_import_boundary(root, call)
    python_rebinding(root, call)
    python_local_imports(root, call)
    module_keys(root, call)
    initializer_visibility(root, call)
    conversion_operator(root, call)
    import_bindings(root, call)
    accessors(root, call)
    budgets(root, call)
    frameworks(root, call)
    reverse_graph(root, call)
    changed_locations(root, call, program)


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "project"
        workspace.mkdir()
        reply_sizes = []
        with wire_session(executable, workspace.parent, "--workspace-mode", "multi-project", reply_sizes=reply_sizes) as session:
            check(executable, workspace, session[2], reply_sizes)

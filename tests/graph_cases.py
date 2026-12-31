"""Lexical scope, qualified call and shadowing regressions across grammars."""

from check_workspace import span, write


def check_bindings(root, call):
    def graph(ext, source, expected, target="run", *, issues=()):
        file = "scopes/example." + ext
        write(root, file, source)
        result = call(dict(file=file, target=target))["evidence"]
        names = [node["qualifiedName"] for node in result["nodes"]]
        assert [(e["spelling"], names[e["callee"]]) for e in result["edges"]] == expected, (file, source, result)
        assert not result["ambiguous"] and [s["reason"] for s in result["unresolved"]] == list(issues), result
        return result

    for ext in ("c", "cpp"):
        graph(ext, "void leaf(void) {} void run(void leaf(void)) { leaf(); }", [], issues=["shadowed"])
        graph(ext, "void leaf(void) {} void run(void) { void (leaf)(void); leaf(); }", [("leaf", "leaf")])
    graph("c", "int leaf(void){return 1;} void run(void){ int a[leaf()]; leaf(); }", [("leaf", "leaf")] * 2)
    loop = "auto leaf(){ return std::array<int,1>{0}; } void run(){for(auto leaf : leaf()) {(void)leaf;} leaf();}"
    graph("cpp", loop, [("leaf", "leaf")] * 2)
    namespace = ("void leaf() {} namespace A { void (*leaf)() = nullptr; } "
                 "namespace A { void run(){ leaf(); ::leaf(); } } void outside(){ leaf(); }")
    graph("cpp", namespace, [("leaf", "leaf")], "outside")
    graph("cpp", namespace, [("::leaf", "leaf")], "A::run", issues=["shadowed"])
    typed_pointer = namespace.replace("(*leaf)()", "(*leaf)(void)")
    graph("cpp", typed_pointer, [("leaf", "leaf")], "outside")
    graph("cpp", typed_pointer, [("::leaf", "leaf")], "A::run", issues=["shadowed"])
    graph("cpp", "void (*leaf)(); namespace A {void leaf(){} void run(){ leaf(); }}",
          [("leaf", "A::leaf")], "A::run")
    zig = ("const A = struct { fn leaf() void {} pub fn run() void { leaf(); } }; "
           "const B = struct { const leaf = A.leaf; pub fn run() void { leaf(); } };")
    graph("zig", zig, [("leaf", "A.leaf")], "A.run")
    graph("zig", zig, [], "B.run", issues=["shadowed"])
    for keyword in ("if", "while"):
        alternate = " else { leaf(); }" if keyword == "if" else ""
        chain = ("fn leaf() -> Option<fn() -> bool> { None } fn run(){ " + keyword +
                 " let Some(leaf) = leaf() && leaf() { leaf(); }" + alternate + " leaf(); }")
        result = graph("rs", chain, [("leaf", "leaf")] * (2 + bool(alternate)), issues=["shadowed"] * 2)
        assert [e["range"] for e in result["edges"]] == [span(chain, "leaf()", i)
                                                          for i in ([1, 4, 5] if alternate else [1, 4])]
    graph("rs", "fn leaf(){} mod x { fn leaf(){} mod y { pub fn run(){ self::f(); super::leaf(); "
          "super::super::leaf(); crate::leaf(); } fn f(){} } }",
          [("self::f", "x::y::f"), ("super::leaf", "x::leaf"), ("super::super::leaf", "leaf"),
           ("crate::leaf", "leaf")], "x::y::run")
    go = "package p\nfunc leaf(){}\nfunc run(ch <-chan func()) {"
    for body in ["switch n:=1;n {case 0: leaf:=func(){}; leaf(); case 1: leaf()}",
                 "select {case leaf:= <-ch: leaf(); default: leaf()}"]:
        result = graph("go", go + body + "}", [("leaf", "leaf")], issues=["shadowed"])
        assert result["edges"][0]["range"] == span(go + body, "leaf()", 2)
    graph("go", "package p\nfunc leaf() any {return nil}\nfunc run(){"
          "switch leaf := leaf().(type) { case func(): leaf() }; leaf() }",
          [("leaf", "leaf")] * 2, issues=["shadowed"])

    graph("py", "def leaf(): pass\nclass A:\n    if FLAG:\n        leaf = 0\n"
          "        def run(self): leaf()\n", [("leaf", "leaf")], "A.run")
    graph("py", "def leaf(): pass\ndef run():\n    [(leaf := x) for x in seq]\n    leaf()\n",
          [], issues=["shadowed"])
    for ext in ("js", "jsx", "ts", "tsx"):
        outer = "class Box { static work(){} } function run(){ class Box { "
        graph(ext, outer + "static work = other; } Box.work(); }", [], issues=["dynamic"])
        graph(ext, outer + "static work(){} } Box.work(); }", [("Box.work", "run.Box.work")])
        graph(ext, "class Box { static #leaf(){} static run(){ Box.#leaf(); this.#leaf(); } }",
              [("Box.#leaf", "Box.#leaf")], "Box.run", issues=["dynamic"])

    java = "class L { static void leaf(){} } class X { "
    graph("java", java + "X L; void run(){ L.leaf(); } }", [], issues=["dynamic"])
    graph("java", java + "void run(X[] list){ for(X L : list) L.leaf(); L.leaf(); } }",
          [("L.leaf", "L.leaf")], issues=["dynamic"])
    for statement in ("try (X L = item) { L.leaf(); } finally { L.leaf(); }",
                      "if (item instanceof X L) { L.leaf(); } else { L.leaf(); }"):
        graph("java", java + "void run(X item){ " + statement + " L.leaf(); } }",
              [("L.leaf", "L.leaf")] * 2, issues=["dynamic"])
    graph("java", java + "void run(){ L.leaf(); { int L = 5; } L.leaf(); } }", [("L.leaf", "L.leaf")] * 2)
    graph("java", "class X { static void leaf(){} static void run(){ class L { static void leaf(){} "
          "static void test(){ leaf(); } } } }", [("leaf", "X.run.L.leaf")], "X.run.L.test")
    graph("swift", "func leaf() {}\nfunc run() { let f = 0, leaf = {}; leaf() }\n", [], issues=["shadowed"])
    for branch in ("if true { let leaf = {}; leaf() }", "for leaf in actions { leaf() }",
                   "if let leaf = action { leaf() }"):
        graph("swift", "func leaf() {}\nfunc run() { " + branch + "; leaf() }\n",
              [("leaf", "leaf")], issues=["shadowed"])
    graph("kt", "fun leaf() {}\nfun run() { for(leaf in leaf()) { leaf() }; leaf() }\n",
          [("leaf", "leaf")] * 2, issues=["shadowed"])
    graph("kts", "for (item in list) { print(item) }\nfun leaf() {}\nfun run(){ leaf() }\n", [("leaf", "leaf")])
    graph("cs", "class X { static void leaf(){} void run(){ foreach(var leaf in leaf()) leaf(); leaf(); } }",
          [("leaf", "X.leaf")] * 2, "X.run", issues=["shadowed"])
    for default in ("x=leaf()", "x: leaf()"):
        graph("rb", f"def leaf; end\ndef run({default}); leaf(); end", [("leaf", "leaf")])
        write(root, "empty.rb", f"def leaf; end\ndef run({default}); end")
        call(dict(file="empty.rb", target="run"), "empty")
    graph("php", "<?php function leaf() {} class C { static function leaf() {} } "
          "function run(){ $x = leaf(...); $y = C::leaf(...); leaf(...$args); C::leaf(); }",
          [("leaf", "leaf"), ("C::leaf", "C.leaf")])
    for name, explicit, path in [(" Util", "Util", "Util"), ("", "Companion", "companion")]:
        graph("kt", "class X { companion object" + name + " { fun leaf() {} } }\n"
              "fun run() { X.leaf(); X." + explicit + ".leaf() }\n",
              [("X.leaf", f"X.{path}.leaf"), (f"X.{explicit}.leaf", f"X.{path}.leaf")])
    graph("kt", "class X { companion object Util { class Y { companion object { fun f() {} } }\n"
          "fun leaf() {} } }\nfun run() { X.leaf() }\n", [("X.leaf", "X.Util.leaf")])
    for decl in ["module A; class Box; def self.f; end; end; end", "class A::Box; def self.f; end; end"]:
        graph("rb", decl + "\ndef run(); A::Box.f(); ::A::Box.f(); x::Box.f(); end\n",
              [("A::Box.f", "A.Box.f"), ("::A::Box.f", "A.Box.f")], issues=["dynamic"])
    graph("rb", "class Box; def self.f; end; end\nmodule A; class Box; def self.f; end; end\n"
          "def run; ::Box.f(); Box.f(); end; end", [("::Box.f", "Box.f"), ("Box.f", "A.Box.f")], "A.run")
    graph("hs", "x `op` y = x\nrun a b = a `op` b\n", [("op", "op")])
    graph("hs", "leaf a = a\nrun a = (leaf) a\n", [("(leaf)", "leaf")])
    graph("hs", "leaf x = x\nrun f = case f of\n  Just leaf -> leaf 1\n  _ -> leaf 1\n",
          [("leaf", "leaf")], issues=["shadowed"])
    graph("hs", "leaf x = x\nrun n = (leaf n :: Maybe Int)\n", [("leaf", "leaf")])
    write(root, "hs/Svc.hs", "module Svc where\nleaf a = a\nother a = a\n")
    for clause, visible in [("()", False), ("(other)", False), ("(leaf)", True),
                            ("hiding (leaf)", False), ("hiding (other)", True)]:
        write(root, "hs/Api.hs", f"module Api where\nimport qualified Svc as L {clause}\nrun a = L.leaf a\n")
        data = call(dict(file="hs/Api.hs", scope="hs", target="run"))["evidence"]
        assert [e["spelling"] for e in data["edges"]] == (["L.leaf"] if visible else []), (clause, data)
        assert [s["reason"] for s in data["unresolved"]] == ([] if visible else ["notFound"]), data
    for ext, template, name in [
        ("kt", "fun leaf() {}\nfun run() { %s }\n", "leaf"),
        ("swift", "func leaf() {}\nfunc run() { %s }\n", "leaf"),
        ("cs", "class C { void leaf() {} void run() { %s; } }", "C.leaf"),
    ]:
        graph(ext, template % "(leaf)()", [("(leaf)", name)])
        file = "scopes/example." + ext
        write(root, file, template % "factory().leaf()")
        incoming = call(dict(file=file, operation="callers", target=name))["evidence"]
        site, = incoming["unresolved"]
        assert not incoming["edges"] and site["spelling"] == "(expression).leaf" and site["reason"] == "dynamic"

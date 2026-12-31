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
    graph("rs", "fn leaf(){} mod x { fn leaf(){} mod y { pub fn run(){ self::f(); super::leaf(); "
          "super::super::leaf(); crate::leaf(); } fn f(){} } }",
          [("self::f", "x::y::f"), ("super::leaf", "x::leaf"), ("super::super::leaf", "leaf"),
           ("crate::leaf", "leaf")], "x::y::run")
    go = "package p\nfunc leaf(){}\nfunc run(ch <-chan func()) {"
    for body in ["switch n:=1;n {case 0: leaf:=func(){}; leaf(); case 1: leaf()}",
                 "select {case leaf:= <-ch: leaf(); default: leaf()}"]:
        result = graph("go", go + body + "}", [("leaf", "leaf")], issues=["shadowed"])
        assert result["edges"][0]["range"] == span(go + body, "leaf()", 2)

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
    graph("java", java + "void run(){ L.leaf(); { int L = 5; } L.leaf(); } }", [("L.leaf", "L.leaf")] * 2)
    graph("java", "class X { static void leaf(){} static void run(){ class L { static void leaf(){} "
          "static void test(){ leaf(); } } } }", [("leaf", "X.run.L.leaf")], "X.run.L.test")
    graph("swift", "func leaf() {}\nfunc run() { let f = 0, leaf = {}; leaf() }\n", [], issues=["shadowed"])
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

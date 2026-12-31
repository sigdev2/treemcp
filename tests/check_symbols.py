"""Definition and node lookup contracts over persistent MCP, JSON CLI and search flags."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import span, wire_session, write
from inspection_cases import check_inspection
from repository_cases import check_repository
from source_cases import check_source


SCRIPT = 'import thing from "pkg";\nconst value = 2;\nclass Box { run() { hidden(); } }\n'
TYPED = SCRIPT + "type Label = string;\n"
FIXTURES = {
    "ruby": ("rb", "require 'pkg'\nvalue = 1\nclass Box\n def run(); hidden(); end\nend\n",
             {"class": "Box", "function": "run", "method": "run", "variable": "value", "import": "'pkg'"},
             "Box.run", "def run()"),
    "kotlin": ("kt", "import api.X as Item\ntypealias Label = String\nclass Box(val value: Int) {\n"
               " fun run() { hidden() }\n}\n",
               {"class": "Box", "type": "Label", "variable": "value", "import": "Item",
                "function": "run", "method": "run"}, "Box.run", "fun run()"),
    "swift": ("swift", "import Tools\ntypealias Label = Int\nclass Box {\n var value: Int\n"
              " func run() { hidden() }\n}\n",
              {"class": "Box", "type": "Label", "variable": "value", "import": "Tools",
               "function": "run", "method": "run"}, "Box.run", "func run()"),
    "php": ("php", "<?php use Lib\\Tool as Item;\ntrait Tag {}\nclass Box { public $value; "
            "function run() { hidden(); } }\n",
            {"class": "Box", "type": "Tag", "variable": "$value", "import": "Item",
             "function": "run", "method": "run"}, "Box.run", "function run()"),
    "haskell": ("hs", "import qualified Lib as Tools\ndata Box = Empty\nvalue = 1\nrun x = hidden()\n",
                {"type": "Box", "variable": "value", "function": "run", "import": "Tools"}, "run", "run x"),
    "zig": ("zig", 'const Box = struct { pub fn run() void { hidden(); } };\nconst value = @import("lib.zig");\n',
            {"type": "Box", "variable": "value", "import": '"lib.zig"', "function": "run", "method": "run"},
            "Box.run", "pub fn run() void"),
    "csharp": ("cs", "using Item = Lib.Tool;\ninterface Tag {}\nclass Box { int value; void run() { hidden(); } }\n",
               {"class": "Box", "type": "Tag", "variable": "value", "import": "Item",
                "function": "run", "method": "run"}, "Box.run", "void run()"),
    "python": ("py", "import sys\ntype Label = str\nvalue = 1\nclass Box:\n    def run(self): hidden()\n",
               {"class": "Box", "function": "run", "method": "run", "variable": "value", "import": "sys", "type": "Label"},
               "Box.run", "def run(self):"),
    "c": ("c", "#include <math.h>\ntypedef int Label;\nint value;\nvoid run(void) { hidden(); }\n",
          {"function": "run", "type": "Label", "variable": "value", "import": "<math.h>"},
          "run", "void run(void)"),
    "cpp": ("hpp", '#include "api.h"\nusing Label = int;\nint value;\nclass Box { void run() { hidden(); } };\n',
            {"class": "Box", "type": "Label", "function": "run", "method": "run", "variable": "value",
             "import": '"api.h"'}, "Box::run", "void run()"),
    "rust": ("rs", "use std::io;\nconst VALUE: i32 = 1;\nstruct Box {}\nimpl Box { fn run() { hidden(); } }\n",
             {"type": "Box", "function": "run", "method": "run", "variable": "VALUE", "import": "std::io"},
             "Box::run", "fn run()"),
    "go": ("go", 'package demo\nimport "fmt"\nvar value int\ntype Box struct{}\nfunc (b Box) run() { hidden() }\n',
           {"type": "Box", "function": "run", "method": "run", "variable": "value", "import": '"fmt"'},
           "Box.run", "func (b Box) run()"),
    "java": ("java", "import api.Label;\ninterface Tag {}\nclass Box { int value; void run() { hidden(); } }\n",
             {"class": "Box", "type": "Tag", "function": "run", "method": "run", "variable": "value",
              "import": "api.Label"}, "Box.run", "void run()"),
    **{language: (ext, source, dict({"class": "Box", "function": "run", "method": "run", "variable": "value",
                                    "import": '"pkg"'}, **types), "Box.run", "run()")
       for language, ext, source, types in [("javascript", "js", SCRIPT, {}), ("typescript", "ts", TYPED, {"type": "Label"}),
                                            ("tsx", "tsx", TYPED + "constView(<Box/>);\n", {"type": "Label"})]},
}

# Full statements for the bindings in FIXTURES. A name alone, an initializer
# without its declaration or an adjacent statement would all be wrong slices.
# Each tuple gives the variable, import and optional type declaration.
BINDINGS = {
    "ruby": ("value = 1", "require 'pkg'", None),
    "kotlin": ("val value: Int", "import api.X as Item", "typealias Label = String"),
    "swift": ("var value: Int", "import Tools", "typealias Label = Int"),
    "php": ("public $value;", "use Lib\\Tool as Item;", "trait Tag {}"),
    "haskell": ("value = 1", "import qualified Lib as Tools", "data Box = Empty"),
    "zig": ('const value = @import("lib.zig");', 'const value = @import("lib.zig");',
            "const Box = struct { pub fn run() void { hidden(); } };"),
    "csharp": ("int value;", "using Item = Lib.Tool;", "interface Tag {}"),
    "python": ("value = 1", "import sys", "type Label = str"),
    "c": ("int value;", "#include <math.h>\n", "typedef int Label;"),
    "cpp": ("int value;", '#include "api.h"\n', "using Label = int;"),
    "rust": ("const VALUE: i32 = 1;", "use std::io;", "struct Box {}"),
    "go": ("var value int", 'import "fmt"', "type Box struct{}"),
    "java": ("int value;", "import api.Label;", "interface Tag {}"),
    **{lang: ("const value = 2;", 'import thing from "pkg";', None if lang == "javascript" else "type Label = string;")
       for lang in ("javascript", "typescript", "tsx")},
}

# The name node, its grammar field and the ancestor chain up to the root.
RUN_NODES = {
    "ruby": ("identifier", "name", "method body_statement class program"),
    "kotlin": ("identifier", "name", "function_declaration class_body class_declaration source_file"),
    "swift": ("simple_identifier", "name", "function_declaration class_body class_declaration source_file"),
    "php": ("name", "name", "method_declaration declaration_list class_declaration program"),
    "haskell": ("variable", "name", "function declarations haskell"),
    "zig": ("identifier", "name", "function_declaration struct_declaration variable_declaration source_file"),
    "csharp": ("identifier", "name", "method_declaration declaration_list class_declaration compilation_unit"),
    "python": ("identifier", "name", "function_definition block class_definition module"),
    "c": ("identifier", "declarator", "function_declarator function_definition translation_unit"),
    "cpp": ("field_identifier", "declarator", "function_declarator function_definition "
                                            "field_declaration_list class_specifier translation_unit"),
    "rust": ("identifier", "name", "function_item declaration_list impl_item source_file"),
    "go": ("field_identifier", "name", "method_declaration source_file"),
    "java": ("identifier", "name", "method_declaration class_body class_declaration program"),
    **{lang: ("property_identifier", "name", "method_definition class_body class_declaration program")
       for lang in ("javascript", "typescript", "tsx")},
}


def declaration_forms(root, call):
    def evidence(file, operation="definitions", **options):
        return call(dict(operation=operation, file=file, **options))["evidence"]

    def names(file, kind):
        item, = evidence(file, kinds=kind, details=True)["items"]
        return [m["qualifiedName"] for m in item["matches"]]

    write(root, "sample.rb", "require 'json'\nrequire_relative 'lib'\nclass Box\n def ready?; true; end\n"
          " def size=(n); @size = n; end\n def self.open; end\nend")
    assert names("sample.rb", "import") == ["'json'", "'lib'"]
    assert names("sample.rb", "method") == ["Box.ready?", "Box.size=", "Box.open"]
    write(root, "sample.kts", "data class Box(val id: Int) { constructor(): this(1) {} }\n"
          "object App { fun go() = 1 }\nfun String?.trimIt() = this?.length\n"
          "fun f() = 1\nfun f(n: Int) = n\nf()\n")
    assert names("sample.kts", "method") == ["Box.constructor", "App.go", "String?.trimIt"]
    assert names("sample.kts", "function")[-2:] == ["f", "f"]
    write(root, "empty.kt", "public enum class Empty {}\nenum class Bare\nenum class Color { RED }\nclass Plain {}\n")
    assert names("empty.kt", "type") == ["Empty", "Bare", "Color"]
    assert names("empty.kt", "class") == ["Plain"]
    assert [entry["kind"] for entry in evidence("empty.kt", "outline")["entries"]] == ["enum"] * 3 + ["class"]
    assert evidence("empty.kt", "source", target="Bare", kind="type")["source"]["text"] == "enum class Bare"
    write(root, "sample.swift", "protocol P { func send(_ x: Int) }\nstruct Box { init(_ x: Int) {} }\n"
          "extension Box { func send<T>(_ x: T, to user: String) async {} \n func send(label x: Int) {} }\n")
    assert names("sample.swift", "type") == ["P", "Box"]
    assert names("sample.swift", "method") == ["Box.init", "Box.send", "Box.send"]
    write(root, "sample.php", "function outside() {}")
    assert not call(dict(operation="outline", file="sample.php"), "empty")["evidence"]["entries"]
    write(root, "sample.php", "<?php use Lib\\{A as X, B}; interface I { function show(); } "
          "trait T { public function t() {} } class C { use T; }")
    assert names("sample.php", "import") == ["X", "B"]
    assert names("sample.php", "method") == ["T.t"]
    write(root, "sample.hs", "module A where\ndata X = Y\ntype Key = Int\nnewtype Age = Age Int\n"
          "choose :: Int -> Int\nchoose 0 = 1\nchoose x | x > 0 = x\n         | otherwise = 0\n")
    assert names("sample.hs", "type") == ["X", "Key", "Age"]
    assert names("sample.hs", "function") == ["choose"]
    write(root, "prototypes.hs", "foo, bar :: Int -> Int\nfoo x = x\nbar x = x\n")
    prototypes = evidence("prototypes.hs", "outline")["entries"]
    assert [(e["kind"], e["name"]) for e in prototypes] == [
        ("prototype", "foo"), ("prototype", "bar"), ("function", "foo"), ("function", "bar")]
    zig = 'const T = opaque { pub fn run() void {} };\ntest run {} test "sample" {} test {}'
    write(root, "sample.zig", zig)
    assert names("sample.zig", "method") == ["T.run"]
    tests = evidence("sample.zig", "outline", explicitRanges=True)["entries"][-3:]
    assert [item["name"] for item in tests] == ["run", '"sample"', "(anonymous)"]
    assert tests[0]["nameRange"] == span(zig, "run", 1) and "nameRange" not in tests[-1]
    refs = evidence("sample.zig", "references", name="run")["references"]
    assert [r["role"] for r in refs] == ["definition", "value"]
    equations = "".join(f"run {n} = {n}\n" for n in range(4096))
    write(root, "many.hs", equations + "after x = x\n")
    counts = evidence("many.hs", "metrics")["totals"]
    assert (counts["functions"], counts["longestFunctionLines"]) == (2, 4096)
    write(root, "many.hs", equations + "run 4096 = 4096\nafter x = x\n")
    for args in (dict(operation="definitions", kinds="function", name="after"), dict(operation="metrics")):
        result = call(dict(args, file="many.hs"), "partial")
        assert result["limitsReached"] == ["analysis"] and not result["clipped"]
        assert result["diagnostics"] == [dict(message="Equation limit reached", path="many.hs")]
    write(root, "sample.cs", "namespace Api; record User(int Id); partial class Box { public Box() {} "
          "public int X { get { return 0; } private set { } } public async Task run<T>() { await read(); } }")
    assert names("sample.cs", "class") == ["Api.User", "Api.Box"]
    assert names("sample.cs", "method") == ["Api.Box.Box", "Api.Box.X.get", "Api.Box.X.set", "Api.Box.run"]

    write(root, "inline.cpp", "struct A { void f() { /* empty */ }; void g() {f();} void (*p)(){}; void h(); };")
    assert names("inline.cpp", "method") == ["A::f", "A::g"]
    assert names("inline.cpp", "variable") == ["A::p"]
    assert evidence("inline.cpp", "metrics")["totals"]["functions"] == 2
    assert "/* empty */" in evidence("inline.cpp", "source", target="A::f")["source"]["text"]
    for ext in ("js", "ts", "tsx"):
        file = "wrapped." + ext
        write(root, file, "const f = (/* note */ ((x) => x)); const g = (function () { return f(1); });")
        assert names(file, "function") == ["f", "g"]
        assert evidence(file, "metrics")["totals"]["functions"] == 2
        selection = evidence(file, "source", target="f", kind="function")["source"]
        assert selection["text"] == "const f = (/* note */ ((x) => x));"

    write(root, "point.c", "typedef struct { int x; int y; } Point;\n")
    entries = evidence("point.c", "outline")["entries"]
    assert [(e["kind"], e["name"], e["parent"]) for e in entries] == [
        ("struct", "(anonymous)", None), ("field", "x", 0), ("field", "y", 0), ("alias", "Point", None)]
    assert evidence("point.c", "metrics")["totals"]["declarations"] == 3
    types, fields = evidence("point.c", kinds=["type", "variable"])["items"]
    assert [m["name"] for m in types["matches"]] == ["Point"]
    assert [m["name"] for m in fields["matches"]] == ["x", "y"]

    write(root, "pair.rs", "pub(crate) struct Pair(i32, i32);\n"
                           "impl Pair { fn left(&self) -> i32 { self.0 } }\n"
                           "impl Pair { fn right(&self) -> i32 { self.1 } }\n")
    entries = evidence("pair.rs", "outline")["entries"]
    assert [(e["kind"], e["qualifiedName"], e["parent"]) for e in entries] == [
        ("struct", "Pair", None), ("impl", "Pair", None), ("function", "Pair::left", 1),
        ("impl", "Pair", None), ("function", "Pair::right", 3)]
    methods, = evidence("pair.rs", kinds="method", details=True)["items"]
    assert [m["declarationRange"] for m in methods["matches"]] == [entries[i]["range"] for i in (2, 4)]

    for file in ("api.d.ts", "api.tsx"):
        write(root, file, "export declare class API {run(): void}\nexport declare type Key = string;\n"
                          "declare namespace N { abstract class B {abstract f(): number;} }\n")
        classes, types = evidence(file, kinds=["class", "type"], details=True)["items"]
        assert [m["qualifiedName"] for m in classes["matches"]] == ["API", "N.B"]
        assert [m["name"] for m in types["matches"]] == ["Key"]
        entries = evidence(file, "outline")["entries"]
        assert [e["qualifiedName"] for e in entries] == ["API", "API.run", "Key", "N", "N.B", "N.B.f"]
        assert entries[0]["signature"] == "export declare class API" and entries[0]["range"]["startByte"] == 0
        assert entries[1]["kind"] == entries[5]["kind"] == "prototype"
        assert entries[1]["parent"] == 0 and entries[4]["parent"] == 3 and entries[5]["parent"] == 4
        totals = evidence(file, "metrics")["totals"]
        assert totals["declarations"] == 6 and totals["functions"] == 0

    file = "ops.cpp"
    source = ("struct Foo {\n  int n;\n  operator int*() const {return nullptr;}\n"
              "  operator int& () {return n;}\n  operator int() const {return n;}\n"
              "  void gone() = delete;\n  ~Foo() = default;\n};")
    write(root, file, source)
    methods = evidence(file, kinds="method", details=True)["items"][0]["matches"]
    assert [m["name"] for m in methods] == ["operator int*", "operator int&", "operator int"]
    for hit in methods:
        location = hit["range"]
        assert source[location["startByte"]:location["endByte"]] == hit["name"]
        assert location["endColumn"] - location["startColumn"] == len(hit["name"])
        exact, = evidence(file, kinds="function", name=hit["name"])["items"][0]["matches"]
        assert exact["range"] == hit["range"]
    assert [e["name"] for e in evidence(file, "outline")["entries"]][-2:] == ["gone", "~Foo"]
    write(root, file, "void leaf(){} struct C { C() try { leaf(); } catch(...) { leaf(); } };")
    totals = evidence(file, "metrics")["totals"]
    assert totals["functions"] == 2 and totals["maxComplexity"] == 2
    assert evidence(file, "outline")["entries"][-1]["signature"] == "C()"

    file = "Phase.java"
    write(root, file, "enum Phase { A {public void run(){}}, B {public void run(){}}; public abstract void run(); }")
    hits = evidence(file, kinds="method", details=True)["items"][0]["matches"]
    assert [m["qualifiedName"] for m in hits] == ["Phase.A.run", "Phase.B.run"]
    assert evidence(file, "metrics")["totals"]["functions"] == 2
    write(root, file, "enum Phase {" + "X"*1025 + " {void run(){} }; void ok(){} }")
    partial = call(dict(operation="outline", file=file), "partial")
    assert not partial["hasSyntaxErrors"] and not partial["clipped"]
    assert [e["qualifiedName"] for e in partial["evidence"]["entries"]] == ["Phase", "Phase.ok"]
    for ext in ("js", "ts", "tsx"):
        file = "gen." + ext
        write(root, file, "const gen = function* () { yield 1; };")
        hit, = evidence(file, kinds="function", details=True)["items"][0]["matches"]
        assert hit["name"] == "gen" and hit["signature"] == "gen = function* ()"
        assert evidence(file, "metrics")["totals"]["functions"] == 1


def check(binary, root, request, suite):
    def call(args, status="complete"):
        reply = request("tools/call", {"name": "symbol_search", "arguments": dict(args, projectRoot=str(root))})
        assert not reply.get("isError"), (args, reply)
        data = reply["structuredContent"]
        cli = subprocess.check_output([binary, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                      input=json.dumps(args).encode(), timeout=20)
        assert data == json.loads(cli) and cli == (reply["content"][0]["text"] + "\n").encode()
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (args, data)
        for item in data.get("evidence", {}).get("items", []):
            assert item["absenceSupported"] == (item["status"] == "empty"), item
            if item["status"] in ("complete", "empty"):
                assert bool(item["matches"]) == (item["status"] == "complete"), item
        return data

    def flags(*args):
        return json.loads(subprocess.check_output([binary, "--workspace-root", root, "search", *args], timeout=20))

    if suite == ["--repository"]:
        check_repository(root, call, flags, FIXTURES)
        return
    if suite == ["--inspection"]:
        check_inspection(root, call, flags, FIXTURES)
        return

    entries = request("tools/call", {"name": "languages"})["structuredContent"]["languages"]
    check_discovery(binary, root, request, entries)
    check_languages(root, call, entries)
    check_source(root, call, flags)
    declaration_forms(root, call)
    check_imports(root, call)
    check_recovery(root, call)
    check_definitions(root, call, flags)
    check_positions(root, call, flags)


def check_discovery(binary, root, request, entries):
    tools = request("tools/list", {})["tools"]
    catalog = {tool["name"]: tool for tool in tools}
    assert len(tools) == 8 and catalog.keys() == {
        "symbol_search", "languages", "syntax_tree", "query_validate", "structural_search", "batch_search",
        "check_workspace", "release_workspace"}
    assert json.loads(subprocess.check_output([binary, "call", "languages"], timeout=10)) == {"languages": entries}
    inputs = catalog["symbol_search"]["inputSchema"]["properties"]
    plan = catalog["symbol_search"]["outputSchema"]["properties"]["plan"]["properties"]
    description = catalog["languages"]["outputSchema"]["properties"]["languages"]["items"]["properties"]
    assert len(entries) == len({entry["id"] for entry in entries})
    for fields in (inputs, plan):
        item = fields["items"]["items"]["properties"]
        assert set(fields["language"]["enum"]) == set(item["language"]["enum"]) == {entry["id"] for entry in entries}
        assert {k: v for k, v in fields["file"].items() if k != "description"} == item["file"]
    for field, key in (("operation", "operations"), ("kinds", "definitionKinds")):
        advertised = {item for entry in entries for item in entry[key]}
        assert all(len(entry[key]) == len(set(entry[key])) for entry in entries)
        variants = [description[key]["items"]]
        if field == "kinds":
            single, multiple = inputs[field]["anyOf"]
            variants.extend([single, multiple["items"], plan[field]["items"]])
            for fields in (inputs, plan):
                variants.extend([fields["kind"], fields["items"]["items"]["properties"]["kind"]])
        else:
            variants.extend([inputs[field], plan[field]])
        assert all(set(schema["enum"]) == advertised for schema in variants), (field, advertised)

    # Probe the complete operation matrix in one session without opening files.
    for entry in entries:
        language = entry["id"]
        ext, _, _, qualified, _ = FIXTURES[language]
        missing = "absent." + ext
        for operation in entry["operations"]:
            args = dict(file=missing, language=language, operation=operation, projectRoot=str(root), dryRun=True)
            if operation in ("callers", "callees", "tests"):
                args.update(scope=missing, target=qualified)
            elif operation == "dependencies":
                args.update(scope=".")
            elif operation == "repository_map":
                args["scope"] = args.pop("file")
            elif operation == "references":
                args.update(name="run")
            elif operation == "source":
                args.update(target=qualified)
            elif operation == "node_at":
                args.update(startByte=0)
            preview = request("tools/call", dict(name="symbol_search", arguments=args))["structuredContent"]
            assert preview["status"] == "planned" and not preview["absenceSupported"], preview
            assert "scanned" not in preview and "evidence" not in preview
            assert preview["plan"]["operation"] == operation and preview["plan"]["language"] == language


def check_slices(rows, language, file, source, names, qualified, declaration):
    variable, imported, alias = BINDINGS[language]
    texts = {"variable": variable, "import": imported, "type": alias}
    if "class" in names:
        # Box is the last declaration except for the scripts' trailing type/JSX.
        texts["class"] = source[source.index("class Box"):].split("\ntype Label")[0].rstrip("\n")
    assert [row["id"] for row in rows] == list(names), (language, rows)
    for row in rows:
        kind = row["id"]
        name = names[kind]
        if kind in ("function", "method"):
            name = qualified
            kind = "method" if "method" in names else "function"
            location = declaration
            text = source.encode()[location["startByte"]:location["endByte"]].decode()
        else:
            if kind == "variable" and language in ("kotlin", "swift", "php", "csharp", "java"):
                name = "Box." + name
            text = texts[kind]
            location = span(source, text)
        assert row["status"] == "complete" and not row["absenceSupported"] and not row["clipped"], (language, row)
        assert not row["limitsReached"] and not row["hasSyntaxErrors"], (language, row)
        assert row["source"] == dict(path=file, kind=kind, qualifiedName=name, text=text, textTruncated=False,
                                     textRange=location, declarationRange=location), (language, row)


def check_languages(root, call, entries):
    assert {e["id"] for e in entries} == set(FIXTURES) == set(RUN_NODES) == set(BINDINGS)
    for entry in entries:
        language = entry["id"]
        ext, source, expected, qualified, signature = FIXTURES[language]
        prefix = {"python": "#", "ruby": "#", "haskell": "--"}.get(language, "//")
        source = prefix + " π\r\n" + source
        file = "source." + ext
        write(root, file, source)
        assert entry["templateVersion"] == 1
        assert set(entry["operations"]) == {"definitions", "references", "outline", "source", "node_at", "callers", "callees", "tests", "metrics", "dependencies", "repository_map"}
        assert set(entry["definitionKinds"]) == set(expected)
        for kind in {"class", "function", "method", "type", "variable", "import"} - set(expected):
            invalid = dict(operation="definitions", language=language, file="absent." + ext, kinds=kind)
            failure = call(invalid, "unsupported")
            assert failure == call(dict(invalid, dryRun=True), "unsupported") and "scanned" not in failure
            call(dict(operation="source", file=invalid["file"], kind=kind, target="run"), "unsupported")
        args = dict(operation="definitions", file=file, kinds=entry["definitionKinds"][::-1], details=True)
        data = call(args)
        assert data["plan"]["templateVersion"] == 1 and data["plan"]["kinds"] == entry["definitionKinds"]
        assert data["scanned"]["treeBuilds"] == data["scanned"]["filesRead"] == 1
        assert "hidden" not in json.dumps(data)
        items = data["evidence"]["items"]
        assert [item["kind"] for item in items] == entry["definitionKinds"]
        end = {"python": "hidden()", "ruby": "end", "haskell": "hidden()"}.get(language, "}")
        declaration = span(source, signature, last=end)
        requests = [dict(id=k, file=file, target=v, kind=k) for k, v in expected.items()]
        selected = call(dict(operation="source", items=requests))
        assert selected["scanned"]["filesRead"] == selected["scanned"]["treeBuilds"] == 1
        check_slices(selected["evidence"]["results"], language, file, source, expected, qualified, declaration)
        compact = []
        for item in items:
            kind = item["kind"]
            assert item["status"] == "complete" and len(item["matches"]) == 1, (language, item)
            hit, = item["matches"]
            name = expected[kind]
            spelling = dict(name=name, path=file, range=span(source, name))
            assert all(hit[key] == value for key, value in spelling.items()), (language, hit)
            compact.append(dict(item, matches=[spelling]))
            if kind in ("function", "method"):
                assert hit == dict(spelling, qualifiedName=qualified, signature=signature,
                                   signatureTruncated=False, declarationRange=declaration), (language, hit)
            elif language in ("ruby", "kotlin", "swift", "php", "haskell", "zig", "csharp"):
                assert hit["signature"] and not hit["signatureTruncated"] and "declarationRange" in hit, hit
            elif (kind == "import" or (kind == "type" and language == "python") or
                  (kind == "variable" and language not in ("c", "cpp"))):
                assert hit == spelling, (language, hit)
        assert call(dict(args, details=False))["evidence"]["items"] == compact

        explicit = call(dict(args, explicitRanges=True))["evidence"]["items"]
        for before, after in zip(items, explicit, strict=True):
            original, = before["matches"]
            named, = after["matches"]
            assert named == {**{k: v for k, v in original.items() if k != "range"}, "nameRange": original["range"]}
        api = call(dict(operation="outline", file=file, language=language, explicitRanges=True))
        selected, = [e for e in api["evidence"]["entries"] if e["qualifiedName"] == qualified]
        assert selected["nameRange"] == span(source, "run") and selected["declarationRange"] == declaration
        assert "range" not in selected

        # Name offsets select syntax nodes. Declaration offsets select graph roots.
        filtered = call(dict(args, name="run"))["evidence"]["items"]
        assert filtered == [i if i["kind"] in ("function", "method") else
                            dict(i, matches=[], status="empty", absenceSupported=True) for i in items]
        function, = next(i["matches"] for i in filtered if i["kind"] == "function")
        position = dict(operation="node_at", language=language, file=file, maxTextBytes=4, maxAncestors=32)
        location = function["range"]
        lookup = call(dict(position, startByte=location["startByte"]))["evidence"]
        assert lookup == call(dict(position, row=location["startRow"], column=location["startColumn"]))["evidence"]
        kind, field, ancestors = RUN_NODES[language]
        assert lookup["node"] == dict(type=kind, field=field, range=location, text="run", textTruncated=False), (
            language, lookup["node"])
        assert [n["type"] for n in lookup["ancestors"]] == ancestors.split(), (language, lookup)
        graph = call(dict(operation="callees", file=file, scope=file, target=function["qualifiedName"],
                          startByte=function["declarationRange"]["startByte"]))
        root_node = dict(path=file, qualifiedName=qualified, range=declaration)
        assert graph["unresolvedDispatch"] and graph["evidence"] == dict(
            nodes=[root_node], edges=[], ambiguous=[], unresolved=[
                dict(caller=root_node, spelling="hidden", reason="notFound", range=span(source, "hidden()"))])
        call(dict(args, name='run") @x (#eq? @x "run'), "empty")
        call(dict(args, name="RUN"), "empty")
        clipped = call(dict(args, kinds="function", maxSignatureBytes=1), "clipped")
        item, = clipped["evidence"]["items"]
        assert clipped["limitsReached"] == ["maxSignatureBytes"] and item["status"] == "clipped"
        assert item["matches"] == [dict(function, signature=signature[:1], signatureTruncated=True)]


def check_imports(root, call):
    # Items identify individual spellings, including aliases and grouped imports.
    cases = [
        ("py", "from __future__ import annotations\n", ["annotations"]),
        ("py", "from __future__ import (annotations as flags,)\n", ["flags"]),
        ("py", "from __future__ import annotations, division as short\n"
               "import os.path as local, sys\nfrom . import utils\nfrom ..models import Base, Model as Entry\n",
         ["annotations", "short", "local", "sys", "utils", "Base", "Entry"]),
        ("go", 'package demo\nimport (\n f "fmt"\n _ "embed"\n)\nimport "os"\n', ['"fmt"', '"embed"', '"os"']),
        ("rs", "pub use crate::api::Run;\nuse std::io::{Read, Write};\n",
         ["crate::api::Run", "std::io::{Read, Write}"]),
        ("java", "import java.util.*;\nimport static java.lang.Math.PI;\n", ["java.util", "java.lang.Math.PI"]),
        ("js", "import './setup'; import * as api from './api'; require('./legacy');", ["'./setup'", "'./api'"]),
        *[(ext, "import type {Props} from './types'; import {type View, run} from './view';",
           ["'./types'", "'./view'"]) for ext in ("ts", "tsx")],
    ]
    for ext, body, names in cases:
        file = "imports." + ext
        source = ("# π\r\n" if ext == "py" else "// π\r\n") + body
        write(root, file, source)
        args = dict(operation="definitions", file=file, kinds="import")
        expected = [dict(name=name, path=file, range=span(source, name)) for name in names]
        item, = call(args)["evidence"]["items"]
        assert item["matches"] == expected, (file, item)
        filtered, = call(dict(args, name=names[-1], details=True, maxMatches=1))["evidence"]["items"]
        assert filtered["matches"] == expected[-1:]
        if ext == "py" and len(names) > 1:
            for original in ("division", "os.path", "Model"):
                call(dict(args, name=original), "empty")


def check_recovery(root, call):
    # Each file contains an actual parser error followed by a usable declaration.
    cases = {
        "rb": ("def bad(x, ); end\ndef ok(); end\n", "x, ", "x"),
        "kt": ("val x = )\nfun ok() {}\n", "= )", "= 1"),
        "swift": ("let x = )\nfunc ok() {}\n", "= )", "= 1"),
        "php": ("<?php $x = ;\nfunction ok() {}", "= ;", "= 1;"),
        "hs": ("bad x = (x + * 1)\nok x = x\n", "+ *", "+"),
        "zig": ("const x = ;\nfn ok() void {}", "= ;", "= 1;"),
        "cs": ("class Box { int bad() { return 1 } void ok() {} }", "1 }", "1; }"),
        "py": ("def bad(: pass\ndef ok(): pass\n", "(:", "():"),
        "c": ("int bad(void){return 1 }\nvoid ok(void) {}", "1 }", "1; }"),
        "hpp": ("int bad(){return 1 }\nvoid ok() {}", "1 }", "1; }"),
        "java": ("class Demo { int bad(){return 1 } void ok(){} }", "1 }", "1; }"),
        "go": ("package p\nfunc bad( {}\nfunc ok(){}\n", "( {", "() {"),
        "rs": ("fn bad( {}\nfn ok() {}\n", "( {", "() {"),
        **{ext: ("function bad() { const a = ; }\nfunction ok() {}", "= ;", "= 1;")
           for ext in ("js", "ts", "tsx")},
    }
    assert set(cases) == {entry[0] for entry in FIXTURES.values()}
    for ext, (source, damaged, repair) in cases.items():
        file = "recover." + ext
        for broken in (True, False):
            text = source if broken else source.replace(damaged, repair)
            write(root, file, text)
            status = "partial" if broken else "complete"
            args = dict(operation="definitions", file=file, kinds="function")
            hit = call(dict(args, name="ok"), status)
            match, = hit["evidence"]["items"][0]["matches"]
            assert match["range"] == span(text, "ok")
            miss = call(dict(args, name="missing"), "partial" if broken else "empty")
            item, = miss["evidence"]["items"]
            assert item["matches"] == [] and item["status"] == miss["status"]
            outline = call(dict(operation="outline", file=file), status)
            assert [e["name"] for e in outline["evidence"]["entries"]].count("ok") == 1
            metrics = call(dict(operation="metrics", file=file), status)
            totals = metrics["evidence"]["totals"]
            assert (totals["errorNodes"] + totals["missingNodes"] > 0) == broken
            for data in (hit, miss, outline, metrics):
                assert data["hasSyntaxErrors"] == broken, (file, data)
            for data in (hit, miss, metrics):
                assert bool(data.get("diagnostics")) == broken, (file, data)


def check_definitions(root, call, flags):
    write(root, "names.go", "package p\nconst a, b, c, d = 1,2,3,4\nconst e = b\ntype A int\n"
                            "func ( /* receiver */ a * /* type */ A) run(){}\n")
    go = dict(operation="definitions", file="names.go", kinds="variable")
    assert [m["name"] for m in call(go)["evidence"]["items"][0]["matches"]] == list("abcde")
    assert len(call(dict(go, name="b"))["evidence"]["items"][0]["matches"]) == 1
    assert call(dict(go, name="d", maxMatches=1))["evidence"]["items"][0]["matches"][0]["name"] == "d"
    method, = call(dict(go, kinds="method", details=True))["evidence"]["items"][0]["matches"]
    assert method["qualifiedName"] == "A.run"

    for ext in ("ts", "tsx"):
        file = "namespace." + ext
        write(root, file, "namespace N {export function run(){return 1}}")
        args = dict(operation="definitions", file=file, kinds="function", name="run", details=True)
        hit, = call(args)["evidence"]["items"][0]["matches"]
        assert hit["qualifiedName"] == "N.run"
        ns, fn = call(dict(operation="outline", file=file))["evidence"]["entries"]
        assert ns["kind"] == "namespace" and fn["qualifiedName"] == "N.run"
        assert call(dict(operation="metrics", file=file))["evidence"]["totals"]["functions"] == 1

    args = dict(operation="definitions", language="cpp", scope="lib", kinds="method", name="run", details=True)
    for i in (1, 2, 3):
        write(root, f"lib/{i}.cpp", f"class Box{i} {{ void run() {{}} }};\n")
    write(root, ".gitignore", "lib/3.cpp\n")
    data = call(args)
    assert flags("definitions", "--language", "cpp", "--kind", "method", "--name", "run", "--details",
                 "--scope", "lib") == data
    assert data["scanned"]["files"] == ["lib/1.cpp", "lib/2.cpp"]
    clipped = call(dict(args, maxMatches=1), "clipped")
    assert clipped["limitsReached"] == ["maxMatches"]
    assert clipped["evidence"]["items"][0]["matches"][0]["qualifiedName"] == "Box1::run"
    subset = call(dict(args, include=["*.cpp"], exclude=["1.cpp"]))
    assert subset["scanned"]["files"] == ["lib/2.cpp"]
    call(dict(args, name="missing", maxFiles=1), "partial")
    call(dict(args, language="c", dryRun=True), "unsupported")
    call(dict(args, language="javascript", kinds="type"), "unsupported")
    call(dict(args, name=""), "invalid")
    call(dict(args, details=False, maxSignatureBytes=1), "invalid")
    file = "lib/1.cpp"
    write(root, file, "class A { void skip() {} void run() {} };\n")
    one = dict(operation="definitions", file=file, kinds="method", name="run", maxMatches=1)
    assert call(one)["evidence"]["items"][0]["matches"][0]["name"] == "run"
    write(root, file, "int other;\n")
    call(one, "empty")
    (root / file).unlink()
    call(one, "failed")

    # Early output limits must never hide a later exact match.
    write(root, file, "class Box { " + "".join(f"void f{i}() {{}} " for i in range(1100)) + "void run() {} };")
    late = call(dict(one, details=True))
    assert late["evidence"]["items"][0]["matches"][0]["qualifiedName"] == "Box::run"
    write(root, file, "class Box { " + "".join(f"void f{i}({'int v, '*100}int z) {{}} " for i in range(200)) + "};")
    large = call(dict(operation="definitions", file=file, kinds="method", maxMatches=200,
                      details=True, maxSignatureBytes=1024), "clipped")
    assert large["limitsReached"] == ["outputBytes"] and len(large["evidence"]["items"][0]["matches"]) < 200
    write(root, file, "namespace n { void Box::run() {} }")
    qualified = call(dict(one, details=True))["evidence"]["items"][0]["matches"][0]
    assert qualified["qualifiedName"] == "n::Box::run" and qualified["range"]["startColumn"] == 24
    write(root, "alias.go", "package api\ntype Label = string\n")
    write(root, "union.rs", "union Label { size: i32 }\n")
    for path in ("alias.go", "union.rs"):
        call(dict(operation="definitions", file=path, kinds="type", name="Label"))
    write(root, "imports.py", "import os.path as path, sys\nfrom math import sin, cos as cosine\n")
    imports = call(dict(operation="definitions", file="imports.py", kinds="import"))
    assert [m["name"] for m in imports["evidence"]["items"][0]["matches"]] == ["path", "sys", "sin", "cosine"]

    for file, source in [
        ("flow.js", "function run(x){if(x){} else {const inner=()=>3; return inner()}}"),
        ("flow.ts", "function run(){try{} catch(e){const inner=()=>3; inner()}}"),
        ("flow.tsx", "function run(x){switch(x){case 1:{const inner=()=>3;return inner()}}}"),
        ("flow.rs", "fn run(){ if true { fn inner(){} inner(); } }"),
    ]:
        write(root, file, source)
        data = call(dict(operation="definitions", file=file, name="inner", details=True, kinds="function"))
        hit, = data["evidence"]["items"][0]["matches"]
        assert hit["range"]["startByte"] == source.index("inner") and hit["qualifiedName"].endswith("inner")
    write(root, "I.java", "interface I { default int /* MARKER */ f(){return 1;} }")
    method = call(dict(operation="definitions", file="I.java", kinds="method", details=True))
    hit, = method["evidence"]["items"][0]["matches"]
    assert hit["qualifiedName"] == "I.f" and hit["signature"] == "default int f()"
    write(root, "User.java", "record User(int id) { User { if(id<0) throw new IllegalArgumentException(); } }")
    entries = call(dict(operation="outline", file="User.java"))["evidence"]["entries"]
    assert [e["qualifiedName"] for e in entries] == ["User", "User.User"]
    totals = call(dict(operation="metrics", file="User.java"))["evidence"]["totals"]
    assert totals["functions"] == 1 and totals["maxComplexity"] == 2
    write(root, "E.java", "enum E { A; public static int leaf(){return 1;} }")
    assert call(dict(operation="metrics", file="E.java"))["evidence"]["totals"]["functions"] == 1

    write(root, "limited/a.py", "def foo():pass\ndef bar():pass\n")
    write(root, "limited/b.py", "class Next: pass\n")
    scan = dict(operation="definitions", language="python", scope="limited", kinds="function", maxMatches=1)
    first = call(scan, "clipped")
    assert first["scanned"]["files"] == ["limited/a.py"] and first["scanned"]["treeBuilds"] == 1
    both = call(dict(scan, kinds=["function", "class"]), "clipped")
    assert both["scanned"]["treeBuilds"] == 2 and both["evidence"]["items"][0]["matches"][0]["name"] == "Next"
    write(root, "limited/a.py", "def foo():pass\n")
    assert call(scan)["scanned"]["treeBuilds"] == 2
    write(root, "long.py", "class " + "A"*1025 + ": pass\nclass Foo: pass\n")
    long = dict(operation="definitions", file="long.py", kinds="class")
    data = call(long, "clipped")
    first, second = data["evidence"]["items"][0]["matches"]
    assert first["nameTruncated"] and second["name"] == "Foo" and data["limitsReached"] == ["nameBytes"]
    for opts in (dict(long, details=True), dict(operation="outline", file="long.py"),
                 dict(operation="metrics", file="long.py")):
        data = call(opts, "partial")
        assert "analysis" in data["limitsReached"] and data["diagnostics"][0]["path"] == "long.py"
        assert "1024" in data["diagnostics"][0]["message"], data

    # The extractor limits the whole qualified UTF-8 name, including the dot.
    # Independent import queries can still prove absence after extraction fails.
    owner = "É"*250
    for size, status in ((523, "complete"), (524, "partial")):
        name = "a"*size
        write(root, "long.py", f"class {owner}:\n    def {name}(self): pass\ndef ok(): pass\n")
        data = call(dict(operation="definitions", file="long.py", kinds=["method", "import", "function"],
                         details=True, maxSignatureBytes=2048), status)
        functions, methods, imports = data["evidence"]["items"]
        assert functions["status"] == methods["status"] == status
        assert imports == dict(kind="import", matches=[], status="empty", absenceSupported=True)
        assert not data["clipped"] and not data["hasSyntaxErrors"]
        if status == "complete":
            method, = methods["matches"]
            assert method["qualifiedName"] == f"{owner}.{name}" and functions["matches"][0] == method
        else:
            assert data["limitsReached"] == ["analysis"] and methods["matches"] == []
            assert [hit["name"] for hit in functions["matches"]] == ["ok"]

        # Source bindings build their qualified names separately from methods.
        write(root, "long.py", f"class {owner}:\n    {name} = 7\n")
        binding = call(dict(operation="source", file="long.py", kind="variable", target=name), status)
        if status == "complete":
            selected = binding["evidence"]["source"]
            assert selected["qualifiedName"] == f"{owner}.{name}" and selected["text"] == f"{name} = 7"
        else:
            assert binding["limitsReached"] == ["analysis"] and "evidence" not in binding


def check_positions(root, call, flags):
    file = "point.py"
    source = "# café\r\ndef π(x):\r\n    return x\r\n".encode()
    path = write(root, file, source)
    lookup = dict(operation="node_at", file=file, language="python")
    point = dict(lookup, row=1, column=4, maxTextBytes=2)
    data = call(point)
    assert call(dict(point, dryRun=True), "planned")["plan"] == data["plan"]
    assert flags("node_at", "--file", file, "--language", "python", "--row", "1", "--column", "4",
                 "--max-text-bytes", "2") == data
    node = data["evidence"]["node"]
    assert node["type"] == "identifier" and node["field"] == "name" and node["text"] == "π"
    assert node["range"] == dict(startByte=13, endByte=15, startRow=1, endRow=1, startColumn=4, endColumn=6)
    assert [a["type"] for a in data["evidence"]["ancestors"]] == ["function_definition", "module"]
    assert call(dict(lookup, startByte=13, maxTextBytes=2))["evidence"] == data["evidence"]
    assert call(dict(point, maxTextBytes=1), "clipped")["evidence"]["node"]["text"] == ""
    assert call(dict(point, maxAncestors=1), "clipped")["limitsReached"] == ["maxAncestors"]
    gap = call(dict(point, column=3, maxChildren=1, maxTextBytes=0), "clipped")["evidence"]
    assert gap["node"]["type"] == "function_definition" and "text" not in gap["node"]
    assert gap["children"] == [{k: node[k] for k in ("field", "type", "range")}]
    assert call(dict(lookup, row=1, column=6))["evidence"]["node"]["type"] == "parameters"
    for pos in (dict(startByte=len(source)), dict(row=3, column=0)):
        assert not call(dict(lookup, **pos), "empty")["evidence"]
    missing = dict(operation="node_at", language="python", startByte=0)
    assert call(missing, "invalid") == call(dict(missing, dryRun=True), "invalid")
    for change in ({}, dict(row=1), dict(column=1), dict(row=1, column=4, startByte=13),
                   dict(startByte=14), dict(row=1, column=5), dict(row=1, column=20), dict(row=4, column=0),
                   dict(startByte=len(source)+1), dict(startByte=-1), dict(startByte=1, maxChildren=65),
                   dict(startByte=2, maxAncestors=33), dict(startByte=1, maxTextBytes=4097),
                   dict(startByte=1, scope="."), dict(startByte=1, kinds="function"), dict(startByte=1, name="x")):
        call(dict(lookup, **change), "invalid")
    inferred = dict(operation="node_at", file=file, startByte=13, maxTextBytes=2)
    assert call(inferred) == flags("node_at", "--file", file, "--start-byte", "13", "--max-text-bytes", "2")
    assert call(inferred)["evidence"]["node"] == node
    for extension in ("h", "unknown"):
        call(dict(inferred, file="missing." + extension, dryRun=True), "invalid")
    call(dict(point, operation="outline"), "invalid")
    write(root, file, "(" * 520 + "x" + ")" * 520)
    deep = call(dict(lookup, startByte=520), "partial")
    assert not deep["evidence"] and not deep["clipped"] and deep["limitsReached"] == ["syntaxDepth"]
    write(root, file, "def broken(:\n")
    assert call(dict(lookup, startByte=4), "partial")["hasSyntaxErrors"]
    write(root, file, "")
    call(dict(lookup, startByte=0), "empty")
    path.unlink()
    call(dict(lookup, startByte=0), "failed")


def check_template_isolation(program):
    with tempfile.TemporaryDirectory() as temp, wire_session(program, Path(temp), "--workers", "4") as session:
        send, receive, _ = session
        args = dict(projectRoot=temp, operation="definitions", language="python", scope=["src"], kinds=["function"])
        path = "src/shared.py"
        names = ["alpha", "bravo", "gamma", "delta"]
        # Concurrent first use, then a same-size edit that moves every name.
        for order in (names, names[::-1]):
            source = "".join(f"def {name}(): pass\n" for name in order)
            write(Path(temp), path, source)
            pending = {}
            for name in names:
                params = dict(name="symbol_search", arguments=dict(args, name=name))
                pending[send("tools/call", params)] = name
            for _ in names:
                reply, _ = receive()
                name = pending.pop(reply["id"])
                result = reply["result"]["structuredContent"]
                assert result["status"] == "complete" and not result["clipped"], result
                item, = result["evidence"]["items"]
                assert item["matches"] == [dict(name=name, path=path, range=span(source, name))], result


if __name__ == "__main__":
    program = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 2:
        check_template_isolation(program)
    with tempfile.TemporaryDirectory() as temp, wire_session(program, Path(temp)) as session:
        check(program, Path(temp), session[2], sys.argv[2:])

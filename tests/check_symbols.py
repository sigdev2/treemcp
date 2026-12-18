"""Independent stage 9 contracts over persistent MCP, JSON CLI and search flags."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import wire_session, write


SCRIPT = 'import thing from "pkg";\nconst value = 2;\nclass Box { run() { hidden(); } }\n'
TYPED = SCRIPT + "type Label = string;\n"
FIXTURES = {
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


def check(binary, root, request):
    def call(args, status="complete"):
        reply = request("tools/call", {"name": "symbol_search", "arguments": dict(args, projectRoot=str(root))})
        data = reply["structuredContent"]
        cli = subprocess.check_output([binary, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                                      input=json.dumps(args).encode(), timeout=20)
        assert data == json.loads(cli) and cli == (reply["content"][0]["text"] + "\n").encode()
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (args, data)
        return data

    def flags(*args):
        return json.loads(subprocess.check_output([binary, "--workspace-root", root, "search", *args], timeout=20))

    entries = request("tools/call", {"name": "languages"})["structuredContent"]["languages"]
    assert {e["id"] for e in entries} == set(FIXTURES)
    for entry in entries:
        language = entry["id"]
        ext, source, expected, qualified, signature = FIXTURES[language]
        file = "source." + ext
        write(root, file, source)
        assert entry["templateVersion"] == 1 and "node_at" in entry["operations"]
        assert set(entry["definitionKinds"]) == set(expected)
        args = dict(operation="definitions", file=file, kinds=list(expected), details=True)
        data = call(args)
        assert data["plan"]["templateVersion"] == 1 and data["plan"]["kinds"] == entry["definitionKinds"]
        assert data["scanned"]["treeBuilds"] == data["scanned"]["filesRead"] == 1
        assert "hidden" not in json.dumps(data)
        actual = {}
        for item in data["evidence"]["items"]:
            kind = item["kind"]
            assert item["status"] == "complete" and len(item["matches"]) == 1, (language, item)
            hit, = item["matches"]
            actual[kind] = hit["name"]
            span = hit["range"]
            assert source.encode()[span["startByte"]:span["endByte"]].decode() == expected[kind]
            if kind in ("function", "method"):
                assert hit["qualifiedName"] == qualified and hit["signature"] == signature, (language, hit)
                assert hit["declarationRange"]["startByte"] <= span["startByte"]
        assert expected == actual
        position = dict(operation="node_at", language=language, file=file, startByte=source.index("run("),
                        maxTextBytes=4, maxAncestors=32)
        node = call(position)["evidence"]["node"]
        assert node["text"] == "run" and node["range"]["endByte"] == source.index("run(") + 3
        assert call(dict(args, name="run", kinds="function"))["evidence"]["items"][0]["matches"][0]["range"] == node["range"]
        call(dict(args, name='run") @x (#eq? @x "run'), "empty")
        call(dict(args, name="RUN"), "empty")
        call(dict(args, kinds="function", maxSignatureBytes=1), "clipped")
        compact = call(dict(args, details=False))
        assert "signature" not in json.dumps(compact["evidence"])
        assert [i["matches"][0]["name"] for i in compact["evidence"]["items"]] == [expected[k] for k in entry["definitionKinds"]]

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
    for change in ({}, dict(row=1), dict(column=1), dict(row=1, column=4, startByte=13),
                   dict(startByte=14), dict(row=1, column=5), dict(row=1, column=20), dict(row=4, column=0),
                   dict(startByte=len(source)+1), dict(startByte=-1), dict(startByte=1, maxChildren=65),
                   dict(startByte=2, maxAncestors=33), dict(startByte=1, maxTextBytes=4097),
                   dict(startByte=1, scope="."), dict(startByte=1, kinds="function"), dict(startByte=1, name="x")):
        call(dict(lookup, **change), "invalid")
    call(dict(operation="node_at", file=file, startByte=1), "invalid")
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


if __name__ == "__main__":
    program = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as temp, wire_session(program, Path(temp)) as session:
        check(program, Path(temp), session[2])

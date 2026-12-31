"""Hand-labelled reverse paths, framework syntax, changed declarations and negative controls."""

import json
import subprocess

from check_workspace import span, write


FRAMEWORKS = {
    "test_check.py": ("def leaf(): pass\ndef test_one(): leaf()\n", "test_one", "name"),
    "check.c": ("void leaf(void) {}\nvoid test_one(void) { leaf(); }", "test_one", "name"),
    "check.cpp": ("void leaf() {}\nTEST(Suite, One) { leaf(); }", "TEST", "macro"),
    "check.rs": ("fn leaf() {}\n#[test]\nfn check() { leaf(); }", "check", "attribute"),
    "check_test.go": ("package a\nfunc leaf() {}\nfunc TestOne(t *testing.T) { leaf() }\n", "TestOne", "name"),
    "Check.java": ("class A { static void leaf() {}\n@org.junit.Test void check() { leaf(); } }",
                   "A.check", "annotation"),
    "check.rb": ('def leaf; end\ndescribe "suite" do\n it "one" do\n leaf()\n end\nend\n', 'it "one"', "callback"),
    "check.kt": ("fun leaf() {}\n@Test\nfun check() { leaf() }\n", "check", "annotation"),
    "check.swift": ("func leaf() {}\n@Test func check() { leaf() }\n", "check", "attribute"),
    "check.php": ("<?php function leaf() {}\nclass A { #[Test] function check() { leaf(); } }",
                  "A.check", "attribute"),
    "Check.hs": ("module Check where\nleaf x = x\nprop_one x = leaf x\n", "prop_one", "name"),
    "check.zig": ('fn leaf() void {}\ntest "one" { leaf(); }\n', 'test "one"', "block"),
    "Check.cs": ("class A { static void leaf() {}\n[Fact] void check() { leaf(); } }", "A.check", "attribute"),
    **{f"check.{ext}": ('function leaf() {}\ndescribe("suite", () => { it("one", () => leaf()); });\n'
                         'it.skip("off", () => leaf()); unrelated("no", () => leaf());\n'
                         'test("shadow", (leaf) => leaf());', 'it "one"', "callback")
       for ext in ("js", "ts", "tsx")},
}


def verify_paths(data):
    evidence = data["evidence"]
    nodes = evidence["nodes"]
    roots = {item["node"] for item in evidence.get("changes", [{"node": 0}]) if "node" in item}
    impact = data["plan"]["operation"] == "callers"
    routes = evidence["impact" if impact else "tests"]
    if impact:
        assert [r["node"] for r in routes] == list(range(len(nodes)))
        assert evidence["affectedFiles"] == list(dict.fromkeys(n["path"] for n in nodes))
    for result in routes:
        current = result["node"]
        hops = len(result["edgePath"])
        assert 0 <= current < len(nodes) and result["hops"] == hops
        assert (hops == 0) == (current in roots) and (impact or hops > 0)
        if hops < 2:
            reason = "root" if hops == 0 else "direct"
        else:
            reason = "transitive" if impact else "helper"
        assert result["reason"] == reason, result
        for index in result["edgePath"]:
            assert 0 <= index < len(evidence["edges"]), result
            edge = evidence["edges"][index]
            assert edge["caller"] == current and 0 <= edge["callee"] < len(nodes)
            current = edge["callee"]
        assert current in roots
    return evidence


def frameworks(root, call):
    assert len(FRAMEWORKS) == 16
    for file, (source, expected, detection) in FRAMEWORKS.items():
        path = "frameworks/" + file
        write(root, path, source)
        args = dict(operation="tests", file=path, target="leaf")
        result = call(args)
        evidence = verify_paths(result)
        assert result["plan"]["depth"] == 3
        assert evidence["tests"] == [dict(node=1, hops=1, edgePath=[0], reason="direct", detection=detection)], result
        assert evidence["nodes"][1]["qualifiedName"] == expected, result
        assert len(evidence["nodes"]) == 2 and not evidence["hints"], result
        # The C and Ruby declarations use leaf(void) and def leaf respectively.
        call_text = "leaf x" if file.endswith(".hs") else "leaf()"
        site = span(source, call_text, 0 if file.endswith((".c", ".rb")) else 1)
        assert evidence["edges"] == [dict(caller=1, callee=0, spelling="leaf", range=site)], (file, evidence)
        if file.endswith(".zig"):
            source = "fn leaf() void {}\ntest leaf { leaf(); }\ntest { leaf(); }\n"
            write(root, path, source)
            blocks = verify_paths(call(args))
            assert [blocks["nodes"][t["node"]]["qualifiedName"] for t in blocks["tests"]] == ["test leaf", "test"]
            start = source.index("test leaf")
            changes = [dict(file=path, startByte=start), dict(file=path, startByte=start, endByte=start + 4),
                       dict(file=path, startByte=0)]
            result = call(dict(operation="callers", scope=path, impact=True, changes=changes), "partial")
            mapped = verify_paths(result)
            assert mapped["changes"] == [dict(status="stale"), dict(status="unmapped"), dict(status="mapped", node=0)]
            assert mapped["nodes"] == blocks["nodes"]
        if file.endswith(".kt"):
            write(root, path, "fun leaf() {}\nclass Suite {\n@org.junit.jupiter.api.RepeatedTest(2)\n"
                  "fun verify() { leaf() }\n@Other(\"Test\")\nfun unrelated() { leaf() }\n}\n")
            methods = verify_paths(call(args))
            assert [methods["nodes"][t["node"]]["qualifiedName"] for t in methods["tests"]] == ["Suite.verify"]
        if file.endswith((".js", ".ts", ".tsx")):
            assert [i["reason"] for i in evidence["unresolved"]] == ["shadowed"]
            assert call(dict(args, operation="callers"), "empty")["evidence"]["nodes"] == evidence["nodes"][:1]
            write(root, path, 'function leaf() {}\ndescribe("suite", () => {\n'
                  '  const helper = () => leaf();\n  test("through", /* note */ function () { helper(); });\n'
                  '  it("shadow", () => { function leaf() {} leaf(); });\n});\n')
            choices = call(args, "ambiguous")["candidates"]
            assert [choice["startRow"] for choice in choices] == [0, 4]
            via = verify_paths(call(dict(args, startByte=0)))
            assert [n["qualifiedName"] for n in via["nodes"]] == ["leaf", "helper", 'test "through"']
            assert [t["edgePath"] for t in via["tests"]] == [[1, 0]]
            assert [n["name"] for n in call(dict(operation="outline", file=path))["evidence"]["entries"]] == ["leaf"]
    check_detection_boundaries(root, call)


def check_detection_boundaries(root, call):
    # Ordinary callers must remain visible as edges without becoming tests.
    cases = [
        ("long.rs", "fn leaf() {}\n#[test]\n" + "// comment\n" * 1400 +
         "fn test_a() { leaf(); }\n" + "// comment\n" * 16 + "fn plain() { leaf(); }",
         [("test_a", "attribute")], ["plain"]),
        ("normal.c", "void leaf(void){} int TEST(void){ leaf(); return 0; }", [], ["TEST"]),
        ("normal.cpp", "void leaf(){} int TEST_F(){ leaf(); return 0; }", [], ["TEST_F"]),
        ("suite_test.go", "package demo\nfunc leaf() {}\nfunc Test(t *testing.T) { leaf() }\n"
         "func Test_Main(t *testing.T) { leaf() }\nfunc Testing(t *testing.T) { leaf() }\n"
         "func (s Suite) TestMethod() { leaf() }\n",
         [("Test", "name"), ("Test_Main", "name")], ["Testing", "Suite.TestMethod"]),
        ("suite.go", "package demo\nfunc leaf() {}\nfunc TestMain(t *testing.T) { leaf() }\n", [], ["TestMain"]),
        ("suite.rs", "fn leaf() {}\n#[tokio :: /* note */ test]\n// comment\n#[ignore]\nasync fn check() { leaf(); }\n"
         "#[cfg(test)]\nfn ordinary() { leaf(); }\nfn plain() { leaf(); }",
         [("check", "attribute")], ["ordinary", "plain"]),
        ("Suite.cs", 'class Suite { static void leaf() {}\n[Xunit.TheoryAttribute] void valid() { leaf(); }\n'
         '[TestCase(1)] void also(int x) { leaf(); }\n[Label("Test")] void invalid() { leaf(); } }',
         [("Suite.valid", "attribute"), ("Suite.also", "attribute")], ["Suite.invalid"]),
        ("Suite.java", 'class Suite { static void leaf() {}\n'
         '@org.junit.jupiter.params. /* note */ ParameterizedTest void valid() { leaf(); }\n'
         '@Label("Test") void invalid() { leaf(); } }', [("Suite.valid", "annotation")], ["Suite.invalid"]),
        ("suite.cpp", "void leaf() {}\nTEST_F(Fixture, Run) { leaf(); }\nTEST_P(Fixture, Other) { leaf(); }\n"
         "OTHER(Fixture, Fake) { leaf(); }", [("TEST_F", "macro"), ("TEST_P", "macro")], ["OTHER"]),
        ("suite.swift", "func leaf() {}\nclass Suite {\n func testValid() { leaf() }\n func check() { leaf() }\n}\n"
         "func testOutside() { leaf() }", [("Suite.testValid", "name")], ["Suite.check", "testOutside"]),
        ("suite.php", "<?php function leaf() {}\nclass Suite { function testValid() { leaf(); }\n"
         "function check() { leaf(); } }\nfunction testOutside() { leaf(); }",
         [("Suite.testValid", "name")], ["Suite.check", "testOutside"]),
        ("suite.rb", 'def leaf; end\ncontext "ctx" do\n specify "good" do\n leaf()\n end\n'
         ' it "parameter" do |x|\n leaf()\n end\n it "bad#{label}" do\n leaf()\n end\nend\n'
         'def test_one; leaf(); end\n', [('specify "good"', "callback"), ("test_one", "name")], []),
        ("suite.js", 'function leaf() {}\nsuite("s", () => { test("ok", (function() { leaf(); })); });\n'
         'test(variable, () => leaf()); test("named", helper);', [('test "ok"', "callback")], []),
    ]
    for name, source, expected, ordinary in cases:
        file = "frameworks/" + name
        write(root, file, source)
        args = dict(operation="tests", file=file, target="leaf")
        graph = verify_paths(call(args, "complete" if expected else "empty"))
        nodes = graph["nodes"]
        assert [(nodes[t["node"]]["qualifiedName"], t["detection"]) for t in graph["tests"]] == expected, (file, graph)
        callers = [nodes[e["caller"]]["qualifiedName"] for e in graph["edges"]]
        assert callers == [n for n, _ in expected] + ordinary, (file, graph)
        assert not graph["hints"] and not graph["unresolved"] and not graph["ambiguous"], (file, graph)


def reverse_graph(root, call):
    file = "impact/api.py"
    write(root, file, "def leaf(): leaf()\n")
    write(root, "impact/bridge.py", "from impact.api import leaf as take\n"
          "def left(): take(); take()\ndef right(): take()\ndef both(): left(); right()\n")
    write(root, "impact/other.py", "def leaf(): pass\n")
    write(root, "impact/ignored/test_bad.py", "from impact.api import leaf\ndef test_ignored(): leaf()\n")
    write(root, "impact/.gitignore", "test_disabled.py\n")
    write(root, "impact/test_disabled.py", "from impact.api import leaf\ndef test_disabled(): leaf()\n")
    write(root, "impact/test_other.py", "from impact.other import leaf\ndef test_other(): leaf()\n")
    write(root, "impact/test_api.py", "from impact.api import leaf\ndef test_unused(): pass\n")
    paths = write(root, "impact/test_flow.py", "from impact.bridge import both\nfrom impact.api import leaf as hit\n"
                  "def test_helper(): both()\ndef test_direct(): hit(); both()\ndef test_leaf(): pass\n"
                  "def test_dynamic(obj): obj.leaf()\n")
    args = dict(operation="tests", file=file, target="leaf", scope=["impact", file], exclude=["ignored/**", "impact/ignored/**"])
    data = call(args)
    assert data["scanned"]["filesRead"] == data["scanned"]["treeBuilds"] == 6
    graph = verify_paths(data)
    assert [n["qualifiedName"] for n in graph["nodes"]] == ["leaf", "left", "right", "test_direct", "both", "test_helper"]
    assert [(e["caller"], e["callee"]) for e in graph["edges"]] == [
        (0, 0), (1, 0), (1, 0), (2, 0), (3, 0), (4, 1), (4, 2), (5, 4), (3, 4)]
    assert [(t["reason"], t["node"], t["edgePath"]) for t in graph["tests"]] == [
        ("direct", 3, [4]), ("helper", 5, [7, 5, 1])]
    assert [(h["reason"], h.get("qualifiedName"), h["path"]) for h in graph["hints"]] == [
        ("file", None, "impact/test_api.py"), ("name", "test_leaf", "impact/test_flow.py")]
    for count in (0, 1):
        limited = call(dict(args, maxNodes=len(graph["nodes"]) + count), "clipped")
        assert limited["limitsReached"] == ["maxNodes"]
        assert limited["evidence"] == dict(graph, hints=graph["hints"][:count])
    assert [u["caller"]["qualifiedName"] for u in graph["unresolved"]] == ["test_dynamic"]
    incoming = dict(args, operation="callers", depth=4, impact=True)
    review = verify_paths(call(incoming))
    assert [i["hops"] for i in review["impact"]] == [0, 1, 1, 1, 2, 3]
    assert review["edges"] == graph["edges"]
    assert review["affectedFiles"] == [file, "impact/bridge.py", "impact/test_flow.py"]
    for option, value in (("maxEdges", 2), ("maxNodes", 2)):
        limited = call(dict(incoming, **{option: value}), "clipped")
        assert limited["limitsReached"] == [option]
        verify_paths(limited)
    partial = call(dict(args, maxFiles=1), "partial")
    assert partial["limitsReached"] == ["maxFiles"] and not partial["clipped"]
    assert len(call(dict(args, depth=1))["evidence"]["tests"]) == 1
    paths.unlink()
    assert not call(args)["evidence"]["tests"]
    assert not call(dict(args, scope="impact/bridge.py"), "empty")["evidence"]["tests"]
    write(root, "impact/over.cpp", "void leaf(int) {} void leaf() {} void test_one() { leaf(); }")
    overload = dict(operation="tests", file="impact/over.cpp", target="leaf")
    call(overload, "ambiguous")
    ambiguous = call(dict(overload, signature="void leaf()"))["evidence"]
    assert ambiguous["ambiguous"] and not ambiguous["tests"] and not ambiguous["edges"]
    # Exercise the serialized evidence budget before either count budget.
    write(root, file, "def leaf(): pass\n" + "".join(
        f"def test_{'a'*850}{i}(): leaf()\n" for i in range(230)))
    for operation in (dict(operation="tests"), dict(operation="callers", impact=True)):
        clipped = call(dict(file=file, scope=file, target="leaf", maxNodes=512, **operation), "clipped")
        graph = verify_paths(clipped)
        assert clipped["limitsReached"] == ["graphOutput"]
        assert 0 < len(graph["edges"]) == len(graph["nodes"]) - 1 < 230
        assert len(graph.get("tests", graph.get("impact"))) == len(graph["edges"]) + int("impact" in operation)


def changes_language(root, call):
    header = dict(file="changes/shared.h", target="leaf")
    write(root, header["file"], "static inline void leaf(void) {}")
    args = dict(operation="callers", impact=True, scope="changes")
    for ext, language in (("c", "c"), ("cpp", "cpp")):
        other = dict(file="changes/extra." + ext, target="extra")
        write(root, other["file"], "void extra(void) {}")
        for items in ([header, other], [other, header]):
            query = dict(args, changes=items)
            preview = call(dict(query, dryRun=True), "planned")["plan"]
            assert preview["language"] == language and preview["changes"] == items
            result = call(query, "empty")
            assert result["plan"] == preview
            graph = verify_paths(result)
            assert [n["path"] for n in graph["nodes"]] == [item["file"] for item in items]
        call(dict(query, language="cpp" if ext == "c" else "c"), "invalid")
    call(dict(args, changes=[header]), "invalid")
    call(dict(args, changes=[header, dict(file="changes/app.py", target="run")]), "invalid")


def changed_locations(root, call, program):
    changes_language(root, call)
    file = "edits/lib.py"
    content = "# π\r\ndef outer():\r\n    def inner(): pass\r\n    inner()\r\ndef run(): outer()\r\n".encode()
    path = write(root, file, content)
    other = "edits/extra.py"
    write(root, other, "from edits.lib import run\ndef launch(): run()\n")
    offset = content.index(b"pass")
    inner = dict(file=file, startByte=offset, endByte=offset+4)
    outer = dict(file=file, target="outer", startByte=content.index(b"def"))
    extra = dict(file=other, target="launch", signature="def launch():")
    changes = [inner, outer, inner, extra, dict(file=file, startByte=content.index(b"def inner"))]
    args = dict(operation="callers", changes=changes, scope="edits", impact=True, depth=3)
    data = call(args)
    assert data["plan"] == call(dict(args, dryRun=True), "planned")["plan"]
    flags = [arg for change in changes for arg in ("--change", json.dumps(change))]
    assert json.loads(subprocess.check_output([program, "--workspace-root", root, "search", "callers",
                      "--scope", "edits", "--impact", "--depth", "3", *flags])) == data
    graph = verify_paths(data)
    assert [item["node"] for item in graph["changes"]] == [0, 1, 0, 2, 0]
    assert [n["qualifiedName"] for n in graph["nodes"]] == ["outer.inner", "outer", "launch", "run"]
    assert [i["hops"] for i in graph["impact"]] == [0, 0, 0, 1]
    assert data["scanned"] == dict(files=[file, other], filesRead=2, treeBuilds=2, filesTruncated=False)

    # Extending past the inner declaration selects its parent. Extending
    # into the following top-level function leaves the interval unmapped.
    ranges = [inner, dict(inner, endByte=inner["endByte"] + 2), dict(inner, endByte=content.index(b"run()")),
              dict(file=file, startByte=0, endByte=3)]  # The last range ends inside π.
    mapped = verify_paths(call(dict(args, changes=ranges), "partial"))
    assert mapped["changes"] == [dict(status="mapped", node=0), dict(status="mapped", node=1),
                                  dict(status="unmapped"), dict(status="stale")]
    assert [n["qualifiedName"] for n in mapped["nodes"][:2]] == ["outer.inner", "outer"]
    signed = dict(file=file, target="outer", signature="def outer():")
    child = dict(file=file, target="inner", signature="def inner():")
    batch = [signed, child, extra, child, dict(child, signature="def inner(x):"), signed]
    result = call(dict(args, changes=batch), "partial")
    assert result["evidence"]["changes"] == [
        dict(node=0, status="mapped"), dict(node=1, status="mapped"), dict(node=2, status="mapped"),
        dict(node=1, status="mapped"), dict(status="stale"), dict(node=0, status="mapped")]
    assert result["scanned"] == data["scanned"]

    # A clipped header must affect only its own selectors. The other signatures
    # share two declaration offsets but still select distinct overloads.
    overloads = "overloads.py"
    write(root, overloads, "def wide(x='" + "a"*2100 + "'): pass\ndef pick(a): pass\ndef pick(b): pass\n")
    wide = dict(file=overloads, target="wide")
    pick = dict(file=overloads, target="pick")
    first = dict(pick, signature="def pick(a):")
    group = [dict(wide, signature="def wide():"), first, dict(pick, signature="def pick(b):"),
             pick, dict(pick, signature="def pick(c):"), wide, first]
    result = call(dict(args, scope=overloads, changes=group), "partial")
    assert result["evidence"]["changes"] == [
        dict(status="partial"), dict(status="mapped", node=0), dict(status="mapped", node=1),
        dict(status="ambiguous"), dict(status="stale"), dict(status="mapped", node=2), dict(status="mapped", node=0)]

    stale = [dict(file=file, startByte=0, endByte=1), dict(file=file, startByte=3, endByte=4),
             dict(inner, deleted=True), dict(outer, startByte=0), dict(file="edits/gone.py", target="gone")]
    partial = call(dict(args, changes=stale+[inner]), "partial")
    assert [c["status"] for c in partial["evidence"]["changes"]] == [
        "unmapped", "stale", "deleted", "stale", "stale", "mapped"]
    assert call(dict(args, maxFiles=1), "partial")["evidence"]["changes"][3]["status"] == "skipped"
    assert call(dict(args, maxNodes=1), "clipped")["evidence"]["changes"][1]["status"] == "clipped"
    # A syntax error prevents a reliable mapping in this file only.
    broken = "broken.py"
    write(root, broken, "def good(): pass\ndef bad(:\n")
    mixed = [dict(file=broken, target="good"), outer, dict(file=broken, startByte=0)]
    partial = call(dict(args, changes=mixed), "partial")
    assert partial["hasSyntaxErrors"] and not partial["clipped"]
    assert verify_paths(partial)["changes"] == [
        dict(status="partial"), dict(status="mapped", node=0), dict(status="partial")]
    for bad in (dict(impact=False), dict(file=file), dict(target="outer"), dict(operation="tests"),
                dict(operation="callees"), dict(changes=[inner]*17), dict(changes=[]),
                dict(changes=[dict(inner, endByte=offset)]), dict(changes=[dict(inner, target="outer")]),
                dict(changes=[dict(outer, signature="def outer():")]), dict(changes=[dict(file=file)]),
                dict(changes=[dict(outer, target="  ")]), dict(changes=[dict(inner, deleted=1)]),
                dict(changes=[dict(inner, unknown=True)]), dict(changes=[dict(inner, startByte=-1)]),
                dict(changes=[outer, dict(extra, file="other.js")]), dict(changes=[dict(inner, file="../lib.py")])):
        for dry in (True, False):
            call(dict(args, **bad, dryRun=dry), "invalid")
    path.write_bytes(b"def replacement(): pass\n")
    assert call(dict(args, changes=[outer, inner]), "partial")["evidence"]["nodes"] == []
    path.unlink()
    assert call(dict(args, changes=[outer]), "partial")["evidence"]["changes"] == [dict(status="stale")]

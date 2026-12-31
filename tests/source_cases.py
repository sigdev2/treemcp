"""Exact declaration slices and ordered independent selections in search.symbols."""

import json

from check_workspace import span, write


def check_source(root, call, flags):
    def select(file, target, **options):
        return dict(operation="source", file=file, target=target, **options)

    def verify(args, original, expected, qualified):
        data = call(args)
        value = data["evidence"]["source"]
        assert data["plan"] == call(dict(args, dryRun=True), "planned")["plan"]
        assert not data["clipped"] and not value["textTruncated"] and not data["limitsReached"]
        assert value["text"] == expected and value["qualifiedName"] == qualified, value
        assert value["textRange"] == value["declarationRange"] == span(original, expected), value
        assert value["path"] == args["file"]
        return data

    for path in ("data.c", "data.cpp"):
        declaration = "struct Data { int value; } /* end */ // more\n;"
        original = declaration + "\nint next;\n"
        write(root, path, original)
        verify(select(path, "Data"), original, declaration, "Data")

    for path, shared in (("shared.js", "var run = () => 1, run = () => 2;"), ("shared.py", "run = run = 5")):
        write(root, path, shared)
        args = select(path, "run")
        choices = call(args, "ambiguous")["candidates"]
        assert [c["startByte"] for c in choices] == [shared.index("run"), shared.rindex("run")], choices
        for choice in choices:
            verify(dict(args, startByte=choice["startByte"]), shared, shared, "run")

    header = "@public\r\n@memo(1)\r\nasync def café(x):\r\n    return '"
    body = header + "👋é'"
    text = "# λ\r\n" + body + "\r\ndef other(): pass\r\n"
    file = "decorated.py"
    path = write(root, file, text)
    args = select(file, "café", kind="function")
    data = verify(args, text, body, "café")
    assert data == flags("source", "--file", file, "--target", "café", "--kind", "function")
    assert data["plan"]["maxTextBytes"] == 4096
    assert call(dict(args, maxTextBytes=8), "clipped")["evidence"]["source"]["text"] == "@public"
    for n in range(8):
        size = len(header.encode()) + n
        result = call(dict(args, maxTextBytes=size), "complete" if n == 7 else "clipped")
        value = result["evidence"]["source"]
        assert value["text"] == body.encode()[:size].decode(errors="ignore")
        assert value["textRange"] == span(text, value["text"]) and value["declarationRange"] == span(text, body)
        assert value["textTruncated"] == result["clipped"] == (n < 7)
        assert result["limitsReached"] == (["maxTextBytes"] if n < 7 else [])
    assert "👋" not in json.dumps(call(dict(operation="outline", file=file)), ensure_ascii=False)
    for ext, prefix, expected, target in (
        ("cpp", "// pre\n", "template<class T>\n[[nodiscard]] T run(T v) { return v; }", "run"),
        ("cpp", "", 'extern "C" int run() { return 2; }', "run"),
        ("rs", "#![allow(unused)]\n", "#[inline]\n#[must_use]\npub fn run() -> u8 { 2 }", "run"),
        ("ts", "const other = 0;\n", "export const run = () => 4;", "run"),
        ("ts", "class Other {}\n", "@sealed\nexport class Box { run() {} }", "Box"),
        ("kt", "", '@Deprecated("old")\nfun run() { }', "run"),
        ("java", "package demo;\n", "@Deprecated class Box { int value; }", "Box"),
        ("cs", "using System;\n", "[Obsolete]\nclass Box { int value; }", "Box"),
        ("php", "<?php\n", "#[Route]\nfunction run() { return 8; }", "run"),
        ("swift", "// pre\n", "@MainActor\nfunc run() -> Int { 1 }", "run"),
        ("hs", "run :: Int -> Int\n", "run 0 = 1\nrun x = x", "run"),
        ("py", "class Box:\n    ", "value = 17", "Box.value"),
        ("py", "", "x = y = 4", "y"),
        ("py", "", "from pkg import label as Item", "Item"),
        ("cpp", "", "int a = 1, b = 2;", "b"),
        ("cpp", "", "struct Box { int value; };", "Box"),
        ("go", "package api\n", "type Box struct{ value int }", "Box"),
    ):
        original = prefix + expected + "\n"
        name = "wrapper." + ext
        write(root, name, original)
        selected = verify(select(name, target), original, expected, target)
        offset = selected["evidence"]["source"]["declarationRange"]["startByte"]
        assert call(select(name, target, startByte=offset))["evidence"] == selected["evidence"]
    declarations = "class emit:\n    pass\n\ndef emit(): return 3\n"
    write(root, "collision.py", declarations)
    collision = select("collision.py", "emit")
    choices = call(collision, "ambiguous")
    assert [c["startRow"] for c in choices["candidates"]] == [0, 3]
    verify(dict(collision, kind="class"), declarations, "class emit:\n    pass", "emit")
    verify(dict(collision, kind="function"), declarations, "def emit(): return 3", "emit")
    call(dict(collision, kind="method"), "stale")
    write(root, "dual.h", "class Box { void run() {} };\n")
    inferred = call(select("dual.h", "Box::run"))
    assert inferred["plan"]["language"] == "cpp" and inferred["evidence"]["source"]["text"] == "void run() {}"
    call(select("dual.h", "run"), "invalid")
    write(root, "attrs.rs", "#[inline]\nfn run() {}\n")
    bare = call(dict(operation="outline", file="attrs.rs"))["evidence"]["entries"][0]["range"]["startByte"]
    assert bare > 0
    source = call(select("attrs.rs", "run", startByte=bare))["evidence"]["source"]
    assert source["declarationRange"]["startByte"] == 0 and source["text"] == "#[inline]\nfn run() {}"
    assert source == call(select("attrs.rs", "run", startByte=0))["evidence"]["source"]
    comments = "// note\n" * 1400
    for long_file, prefix, expected, name in [
        ("attrs.rs", "#[inline]\nfn other() {}\n", "#[test]\n" + comments + "fn run() {}", "run"),
        ("plain.ts", "class Other {}\n" + comments, "function run() {}", "run"),
        ("data.cpp", "int before;\n", "struct Data {}\n" + comments + ";", "Data"),
    ]:
        write(root, long_file, prefix + expected + "\n")
        verify(select(long_file, name, maxTextBytes=16384), prefix + expected, expected, name)
    template = "template<class T> class Box { T value; };"
    write(root, "template.hpp", template)
    verify(select("template.hpp", "Box", kind="class"), template, template, "Box")
    name = "over.cpp"
    first = "int pick(int n) { return n; }"
    second = "double pick(double n) { return n * 2; }"
    original = first + "\n" + second
    overloads = write(root, name, original)
    pick = select(name, "pick")
    ambiguous = call(pick, "ambiguous")
    assert ambiguous["next"] == "chooseTarget" and "evidence" not in ambiguous
    assert [c["signature"] for c in ambiguous["candidates"]] == ["int pick(int n)", "double pick(double n)"]
    offset = span(original, second)["startByte"]
    pinned = dict(pick, startByte=offset)
    verify(pinned, original, second, "pick")
    verify(dict(pick, signature=" pick(double n) "), original, second, "pick")
    overloads.write_bytes(first.encode())
    for old in (pinned, dict(pick, signature="double pick(double n)")):
        stale = call(old, "stale")
        assert stale["next"] == "refreshTarget" and "evidence" not in stale
    overloads.write_bytes(original.encode())
    write(root, "many.py", "".join(f"def run(x={i}): return x\n" for i in range(300)))
    many = select("many.py", "run")
    choices = call(many, "ambiguous")
    assert len(choices["candidates"]) == 8 and choices["clipped"] and choices["limitsReached"] == ["candidates"]
    late = call(dict(many, signature="def run(x=299):"))
    assert late["evidence"]["source"]["text"] == "def run(x=299): return x"
    long_name = "def run(x='" + "x"*2100 + "'): pass\n"
    write(root, "many.py", long_name)
    assert call(many)["evidence"]["source"]["text"] == long_name.rstrip()
    assert call(dict(many, signature="run(x)"), "partial")["limitsReached"] == ["maxSignatureBytes"]

    # Group by file and grammar, then report in input order even for failed or repeated selections.
    write(root, "dual.h", "int ok(void) { return 1; }\n")
    write(root, "blocked/.gitignore", "private.py\n")
    write(root, "blocked/private.py", "def secret(): pass\n")
    write(root, "bad.py", "def run(: pass\n")
    a = dict(id="a", file=file, target="café")
    b = dict(id="b", file="dual.h", language="c", target="ok")
    group = dict(operation="source", items=[a, b, dict(a, id="again", signature="@public @memo(1) async def café(x):"),
                                           dict(b, id="cpp", language="cpp")])
    result = call(group)
    assert result["plan"] == call(dict(group, dryRun=True), "planned")["plan"]
    assert result == flags("source", *(flag for i in group["items"] for flag in ("--item", json.dumps(i))))
    assert result["scanned"] == dict(files=[file, "dual.h"], filesRead=2, treeBuilds=3, filesTruncated=False)
    rows = result["evidence"]["results"]
    assert rows[0]["source"] == rows[2]["source"] == data["evidence"]["source"]
    assert rows[1]["source"] == rows[3]["source"]
    for error in (dict(file=file), dict(language="python"), dict(target="run"), dict(signature="run"),
                  dict(startByte=0), dict(kind="method"), dict(scope="."), dict(maxTextBytes=0),
                  dict(maxTextBytes=32769), dict(items=[a, dict(b, target=" ")]),
                  dict(items=[a, dict(b, signature="ok", startByte=1)]), dict(items=[dict(id="1", file=file)]),
                  dict(items=[a, a]), dict(items=[a, dict(b, file="../bad.h")]), dict(items=[dict(a, name="x")]),
                  dict(items=[dict(a, maxTextBytes=2)]), dict(operation="outline")):
        invalid = dict(group, **error)
        assert call(invalid, "invalid") == call(dict(invalid, dryRun=True), "invalid")
    for bad in (dict(file=file), dict(file=file, target=" "), dict(file=file, target="run", signature=" "),
                dict(file=file, target="run", kinds="function"), dict(target="run")):
        call(dict(operation="source", **bad), "invalid")
    call(dict(group, items=[a, dict(b, kind="class")]), "unsupported")
    mixed = [a, dict(id="denied", file="blocked/private.py", target="secret"),
             dict(id="missing", file="missing.py", target="run"), dict(id="amb", file=name, target="pick"),
             dict(id="gone", file=file, target="café", startByte=1), dict(id="bad", file="bad.py", target="run"), b]
    result = call(dict(group, items=mixed, maxTextBytes=8), "partial")
    assert result["clipped"] and result["hasSyntaxErrors"] and not result["absenceSupported"]
    rows = result["evidence"]["results"]
    assert [r["id"] for r in rows] == [i["id"] for i in mixed]
    assert [r["status"] for r in rows] == [
        "clipped", "failed", "failed", "ambiguous", "stale", "partial", "clipped"], rows
    assert rows[3]["candidates"] == ambiguous["candidates"] and not any(r["absenceSupported"] for r in rows)
    assert not any("source" in r for r in rows[1:-1])
    path.write_bytes(b"def large(): return '" + b"\\\\"*30000 + b"'\n")
    large = select(file, "large")
    clipped = call(large, "clipped")
    assert len(clipped["evidence"]["source"]["text"].encode()) == 4096
    items = [dict(id=str(i), file=file, target="large") for i in range(15)] + [b]
    huge = call(dict(group, items=items, maxTextBytes=32768), "clipped")
    rows = huge["evidence"]["results"]
    assert huge["scanned"]["filesRead"] == huge["scanned"]["treeBuilds"] == 1
    assert huge["limitsReached"] == ["maxTextBytes", "outputBytes"]
    assert [r["status"] for r in rows] == ["clipped"] * 2 + ["skipped"] * 14
    assert all(r["clipped"] and not r["absenceSupported"] for r in rows)

    # Leave room to parse the second file but not to display its error row.
    write(root, "large.py", 'def f(): return "' + 'x' * 32768 + '"\n')
    items = [dict(id=str(i), file="large.py", target="f") for i in range(6)]
    row, = call(dict(group, items=items[:1], maxTextBytes=32000), "clipped")["evidence"]["results"]
    del row["id"]  # IDs are outside the shared row budget.
    overhead = len(json.dumps(row, separators=(",", ":")).encode()) - 32000
    limit = (192 * 1024 - 64) // len(items) - overhead
    items.append(dict(id="bad", file="bad.py", target="bad"))
    full = call(dict(group, items=items, maxTextBytes=limit), "partial")
    assert full["scanned"]["treeBuilds"] == 2 and full["hasSyntaxErrors"] and full["clipped"]
    assert full["evidence"]["results"][-1]["status"] == "skipped" and "outputBytes" in full["limitsReached"]
    path.unlink()
    assert call(group, "partial")["evidence"]["results"][2]["status"] == "failed"
    write(root, "dense.py", "value = 0\n" * 4097 + "def last(): return 7\n")
    items = [dict(id=name, file="dense.py", target=name) for name in ("value", "last")]
    dense = call(dict(group, items=items), "partial")
    full, unique = dense["evidence"]["results"]
    assert full["status"] == "partial" and "analysis" in full["limitsReached"] and "source" not in full
    assert unique["status"] == "complete" and unique["source"]["text"] == "def last(): return 7"

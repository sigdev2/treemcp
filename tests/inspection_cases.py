"""Stage 14. Expected spellings, doc attachments and syntax roles are independent of the extractor."""

from check_workspace import span, write


DOCS = {
    "py": ('@logged\ndef run():\n    # note\n    """Run."""\n    return 1\n', '"""Run."""'),
    "cpp": ("/// Run.\ntemplate<class T> void run() {}", "/// Run."),
    "c": ("/** Run. */\nvoid run(void) {}", "/** Run. */"),
    "rs": ("/// Run.\n#[inline]\nfn run() {}", "/// Run.\n"),
    "go": ("package demo\n// Run.\nfunc run() {}\n", "// Run."),
    "java": ("class C {\n/** Run. */\n@Test void run() {} }", "/** Run. */"),
    "rb": ("# Run.\ndef run; end", "# Run."),
    "kt": ("/** Run. */\n@Test\nfun run() {}\n", "/** Run. */"),
    "swift": ("/// Run.\n@test\nfunc run() {}", "/// Run."),
    "php": ("<?php\n/** Run. */\n#[Test]\nfunction run() {}", "/** Run. */"),
    "hs": ("-- | Run.\nrun :: Int -> Int\nrun x = x\n", "-- | Run."),
    "zig": ("/// Run.\npub fn run() void {}", "/// Run."),
    "cs": ("class C {\n/// Run.\n[Api]\nvoid run() {} }", "/// Run.\n"),
    "js": ("/** Run. */\nexport const run = () => {};", "/** Run. */"),
    **{ext: ("class C {\n/** Run. */\n@test\nrun() {} }", "/** Run. */") for ext in ("ts", "tsx")},
}


def check_inspection(root, call, flags, fixtures):
    for language, (ext, source, kinds, qualified, _) in fixtures.items():
        file = "identifier." + ext
        write(root, file, source)
        refs = dict(operation="references", file=file)
        variable = call(dict(refs, name=kinds["variable"]))["evidence"]["references"]
        assert variable[0]["role"] == "definition", (language, variable)
        if language == "python":
            alias, = call(dict(refs, name="Label"))["evidence"]["references"]
            assert alias["role"] == "definition"
        definition, = call(dict(refs, name="run"))["evidence"]["references"]
        assert definition["role"] == "definition" and definition["range"] == span(source, "run"), definition
        invocation, = call(dict(refs, name="hidden"))["evidence"]["references"]
        assert invocation == dict(name="hidden", role="call", resolution="nameOnly", enclosing=qualified,
                                  path=file, range=span(source, "hidden")), invocation
        hit, = call(dict(operation="definitions", kinds="function", file=file,
                         qualifiedName=qualified))["evidence"]["items"][0]["matches"]
        assert hit["qualifiedName"] == qualified and hit["range"] == definition["range"]

    for ext, (source, expected) in DOCS.items():
        file = "docs." + ext
        write(root, file, source)
        opts = dict(operation="definitions", kinds="function", file=file, documentation=True)
        hit, = call(opts)["evidence"]["items"][0]["matches"]
        doc = hit["documentation"]
        assert doc == dict(status="present", summary=expected, summaryTruncated=False, range=span(source, expected),
                           summaryRange=span(source, expected)), (file, doc)
        api = call(dict(operation="outline", documentation=True, file=file))["evidence"]["entries"]
        assert [e["documentation"] for e in api if e["kind"] == "function"] == [doc], (file, api)
        call(dict(opts, missingDocs=True), "empty")
        if ext != "py":
            write(root, file, source.replace(expected, expected + "\n"))
            missing, = call(dict(opts, missingDocs=True))["evidence"]["items"][0]["matches"]
            assert missing["documentation"] == dict(status="missing")

    file = "api.py"
    defs = dict(operation="definitions", file=file, kinds="function")
    source = ('class Api:\r\n    """API"""\r\n    @logged\r\n    def ok(self):\r\n'
              '        """\u03c0\r\nsecond"""\r\n        pass\r\n'
              '    # no docstring\r\n    def missing(self):\r\n        print("literal")\r\n        "too late"\r\n'
              'def dynamic(): f"text"\r\ndef binary(): b"text"\r\n')
    write(root, file, source)
    for size, summary in ((4, '"""'), (5, '"""\u03c0'), (6, '"""\u03c0'), (7, '"""\u03c0\r\n')):
        result = call(dict(defs, documentation=True, name="ok", maxDocBytes=size), "clipped")
        doc = result["evidence"]["items"][0]["matches"][0]["documentation"]
        assert doc["summary"] == summary and doc["summaryTruncated"]
        assert doc["summaryRange"] == span(source, summary, 2 if size == 4 else 0)
        assert doc["range"] == span(source, '"""\u03c0\r\nsecond"""')
        assert result["limitsReached"] == ["maxDocBytes"]
    missing = call(dict(defs, missingDocs=True))
    assert [m["name"] for m in missing["evidence"]["items"][0]["matches"]] == ["missing", "dynamic", "binary"]
    assert flags("definitions", "--file", file, "--kind", "function", "--missing-docs") == missing
    api = dict(operation="outline", file=file, missingDocs=True)
    one = call(dict(api, maxEntries=1), "clipped")
    row, = one["evidence"]["entries"]
    assert row["qualifiedName"] == "Api.missing" and row["parent"] is None
    group = call(dict(operation="outline", items=[dict(id=str(i), file=file) for i in range(2)], missingDocs=True))
    assert group["scanned"]["treeBuilds"] == group["scanned"]["filesRead"] == 1
    assert group["evidence"]["results"][1]["entries"] == call(api)["evidence"]["entries"]
    write(root, file, "def good(): pass\nif (\n")
    partial = call(dict(defs, documentation=True), "partial")
    assert partial["evidence"]["items"][0]["matches"][0]["documentation"]["status"] == "incomplete"
    assert not call(api, "partial")["evidence"]["entries"]
    write(root, file, "tag = 1\n")
    variable = dict(defs, documentation=True, kinds="variable", prefix="ta")
    assert call(variable)["evidence"]["items"][0]["matches"][0]["documentation"] == dict(status="unsupported")
    write(root, "docs.cpp", "int ignored; /// trailing\nvoid a() {}\n// unrelated\nvoid b() {}")
    assert len(call(dict(defs, file="docs.cpp", missingDocs=True))["evidence"]["items"][0]["matches"]) == 2

    file = "filter.cpp"
    source = "".join(f"void old{i}() {{}}\n" for i in range(300))
    source += ("namespace A { struct Box { void get() {} }; }\n"
               "namespace B { struct Box { void get() {} void get(int n) {} void get_more() {} "
               "bool operator==(int) { return true; } }; }")
    write(root, file, source)
    methods = dict(operation="definitions", kinds="method", file=file)
    exact = dict(methods, qualifiedName="B::Box::get", details=True)
    rows = call(exact)["evidence"]["items"][0]["matches"]
    assert len(rows) == 2 and rows[0]["signature"] != rows[1]["signature"]
    assert call(dict(methods, owner="B::Box", name="get", details=True))["evidence"]["items"][0]["matches"] == rows
    assert call(exact) == flags("definitions", "--kind", "method", "--file", file,
                                "--qualified-name", "B::Box::get", "--details")
    prefixed = dict(methods, kinds="function", owner="B::Box", prefix="get", maxMatches=3)
    assert [m["name"] for m in call(prefixed)["evidence"]["items"][0]["matches"]] == ["get", "get", "get_more"]
    assert call(prefixed) == flags("definitions", "--file", file, "--kind", "function", "--owner", "B::Box",
                                   "--prefix", "get", "--max-matches", "3")
    call(dict(methods, name="operator==", owner="B::Box", maxMatches=1))
    for option in (dict(prefix="Get"), dict(name="get.*"), dict(owner="Box"), dict(qualifiedName="B.Box.get")):
        call(dict(methods, **option), "empty")
    for args in (dict(methods, name="a", prefix="a"), dict(exact, owner="B"), dict(exact, name="get"),
                 dict(exact, prefix="get"), dict(defs, maxDocBytes=1), dict(defs, missingDocs=True, documentation=False),
                 dict(api, maxDocBytes=2), dict(api, prefix="x"), dict(operation="references"),
                 dict(operation="references", name="x", kinds="function"), dict(operation="metrics", minLines=0),
                 dict(operation="metrics", minNesting=1, details=False),
                 dict(operation="metrics", scope=".", language="python", totalsOnly=True, breakdown=True)):
        if "scope" not in args:
            args["file"] = "absent.py"
        for preview in (True, False):
            call(dict(args, dryRun=preview), "invalid")
    for kind in ("variable", "import", "type"):
        for option in (dict(missingDocs=True), dict(owner="X"), dict(qualifiedName="X.f")):
            call(dict(defs, file="absent.py", kinds=kind, **option), "unsupported")

    for extension, snippet in [
        ("js", "const id = token => token;"),
        ("ts", "function id(token: string) {return token}"),
        ("tsx", "function id(token?: string) {return token}"),
        ("rs", "fn id(token: usize) -> usize { token }"),
        ("py", "def id(*token): return token"),
        ("py", "def id(**token): return token"),
    ]:
        file = "params/id." + extension
        write(root, file, snippet + "\n")
        rows = call(dict(operation="references", name="token", file=file))["evidence"]["references"]
        assert [item["role"] for item in rows] == ["definition", "value"], (snippet, rows)

    refs = dict(operation="references", name="token", file="refs/a.py")
    text = ('# token\nfrom lib import token as alias\nlabel = "token"\n'
            'def outer(token):\n    token()\n    obj.token()\n    x = obj.token\n    return token\n'
            'def token(): pass\nalias()\n')
    path = write(root, refs["file"], text)
    found = call(refs)
    assert flags("references", "--file", refs["file"], "--name", "token") == found
    hits = found["evidence"]["references"]
    assert [r["role"] for r in hits] == ["import", "definition", "call", "call", "member", "value", "definition"]
    assert [r["range"] for r in hits] == [span(text, "token", i) for i in (1, 3, 4, 5, 6, 7, 8)]
    assert all(r["enclosing"] == "outer" and r["resolution"] == "nameOnly" for r in hits[1:-1])
    assert [r["role"] for r in call(dict(refs, name="alias"))["evidence"]["references"]] == ["import", "call"]
    write(root, "refs/b.py", 'def token(): pass\n')
    write(root, "refs/.gitignore", "skip.py\n")
    write(root, "refs/skip.py", "token()\n")
    scope = dict(operation="references", name="token", scope=["refs", "refs/b.py"], language="python")
    scoped = call(scope)
    assert scoped["scanned"]["files"] == ["refs/a.py", "refs/b.py"] and len(scoped["evidence"]["references"]) == 8
    assert call(dict(scope, maxMatches=7), "clipped")["limitsReached"] == ["maxMatches"]
    call(dict(scope, maxFiles=1, name="absent"), "partial")
    call(dict(scope, exclude=["refs/a.py"], name="alias"), "empty")
    write(root, refs["file"], '# \u03c0\r\ndef \u03c0(): pass\r\n')
    call(refs, "empty")
    assert call(dict(refs, name="\u03c0"))["evidence"]["references"][0]["range"] == span('# \u03c0\r\ndef \u03c0(): pass\r\n', "\u03c0", 1)
    path.unlink()
    call(refs, "failed")

    # Bound serialized evidence independently of the number of matches.
    label = "v"*950
    write(root, refs["file"], "def wrap():\n    " + ("; ".join([label]*200)) + "\n")
    full = call(dict(refs, name=label, maxMatches=200), "clipped")
    assert full["limitsReached"] == ["outputBytes"] and 0 < len(full["evidence"]["references"]) < 200
    write(root, refs["file"], "("*300 + "token" + ")"*300)
    assert call(refs, "partial")["limitsReached"] == ["analysis"]
    write(root, refs["file"], 'f"token {token}"\n')
    interpolated, = call(refs)["evidence"]["references"]
    assert interpolated["range"] == span('f"token {token}"\n', "token", 1)
    write(root, refs["file"], "def bad(:\n    token()\n")
    assert call(refs, "partial")["hasSyntaxErrors"]

    text = ('def outer():\n    def inner(x):\n        if x:\n            while x: pass\n    return 0\n'
            'def tie(x):\n    if x:\n        while x: pass\n')
    write(root, "scores/a.py", text)
    write(root, "scores/b.py", "def simple(): pass\n")
    metrics = dict(operation="metrics", language="python", scope="scores", details=True)
    base = call(metrics)["evidence"]
    assert [e["complexity"] for e in base["functions"]] == [1, 3, 3, 1]
    limited = dict(metrics, minComplexity=3, minLines=3, minNesting=2, breakdown=True)
    result = call(limited)
    assert flags("metrics", "--scope", "scores", "--language", "python", "--min-lines", "3", "--min-complexity", "3",
                 "--min-nesting", "2", "--breakdown") == result
    for args, status, names in ((limited, "complete", ["outer.inner", "tie"]),
                               (dict(limited, maxEntries=1), "clipped", ["outer.inner"]),
                               (dict(limited, minLines=4), "complete", [])):
        evidence = call(args, status)["evidence"]
        assert evidence["totals"] == base["totals"] and evidence["files"] == base["files"]
        assert [f["qualifiedName"] for f in evidence["functions"]] == names
        for f in evidence["functions"]:
            assert f["breakdown"] == dict(base=1, decisions=dict(if_statement=1, while_statement=1))

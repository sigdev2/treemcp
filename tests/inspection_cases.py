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


# Each snippet contains a binding, a use and a string literal with the
# same spelling. The latter must not appear even as an unresolved value.
PARAMETERS = {
    "py": 'def run(token): return use(token, "token")',
    "rb": 'def run(token); use(token, "token"); end',
    "hs": 'run token = use token "token"\n',
    "php": "<?php function run($token) { consume($token, '$token'); }",
    "rs": 'fn run(token: usize) { consume(token, "token"); }',
    "go": 'package demo\nfunc run(token int) { use(token, "token") }\n',
    "swift": 'func run(_ token: Int) { use(token, "token") }',
    "kt": 'fun run(token: Int) { use(token, "token") }\n',
    "zig": 'fn run(token: usize) void { use(token, "token"); }',
    "js": 'function run(token) { use(token, "token"); }',
    **{ext: 'function run(token: number) { use(token, "token"); }' for ext in ("ts", "tsx")},
    **{ext: 'void run(int token) { use(token, "token"); }' for ext in ("c", "hpp")},
    **{ext: 'class C { void run(int token) { use(token, "token"); } }' for ext in ("java", "cs")},
}


def check_roles(root, call):
    def roles(ext, source, name, expected, enclosing="run"):
        file = "roles/example." + ext
        write(root, file, source)
        rows = call(dict(operation="references", file=file, name=name))["evidence"]["references"]
        assert rows == [dict(name=name, path=file, role=role, resolution="nameOnly", enclosing=enclosing,
                             range=span(source, name, i)) for i, role in enumerate(expected)], (file, source, rows)

    for ext, source in PARAMETERS.items():
        roles(ext, source, "$token" if ext == "php" else "token", ["definition", "value"],
              "C.run" if ext in ("java", "cs") else "run")

    # A receiver, the selected method and the same member read as a value
    # have different roles even through generic or parenthesized targets.
    for ext, source in [
        ("cpp", "void run() { token.get(); obj.token<int>(); auto x = obj.token; }"),
        ("cs", "class C { void run() { token.Get(); obj.token<int>(); var x = obj.token; } }"),
        ("ts", "function run() { token.get(); (obj.token)(); const x = obj.token; }"),
        ("swift", "func run() { token.get(); obj.token(); let x = obj.token }"),
        ("kt", "fun run() { token.get(); obj.token(); val x = obj.token }\n"),
        ("go", "package demo\nfunc run() { token.get(); obj.token(); x := obj.token }\n"),
    ]:
        roles(ext, source, "token", ["value", "call", "member"], "C.run" if ext == "cs" else "run")
    rust = "fn run() { token::<T>(); obj.token::<T>(); A::token::<T>(); }"
    roles("rs", rust, "token", ["call"] * 3)
    roles("rs", rust, "T", ["value"] * 3)
    roles("php", "<?php function run() { $obj->token(); $obj?->token(); $x = $obj->token; }",
          "token", ["call", "call", "member"])
    roles("py", "def run(): " + "(" * 160 + "token" + ")" * 160 + "(); token(token)",
          "token", ["call", "call", "value"])
    roles("go", "package p\nfunc run(fs []func()){for _,token:=range fs {token()}; for _,token=range fs {}}",
          "token", ["definition", "call", "value"])
    roles("go", "package p\nfunc run(ch <-chan func()){select {case token:= <-ch: token()}}",
          "token", ["definition", "call"])
    roles("go", "package p\nfunc run(x any){switch token:=x.(type){case func(): token()}}",
          "token", ["definition", "call"])
    for ext in ("js", "ts", "tsx"):
        for pattern in ("{token}", "{key: token}", "{token = fallback()}", "[token]", "{...token}", "[...token]"):
            roles(ext, "function run(){ const " + pattern + " = data; token(); }",
                  "token", ["definition", "call"])
        roles(ext, "function run(){ const {token: x, y = token()} = data; }", "token", ["value", "call"])
    roles("py", "def run():\n    for token in seq: use(token)\n    with f() as token: use(token)\n",
          "token", ["definition", "value"] * 2)
    roles("py", "def run(): return [token for token in seq if (saved := token)]",
          "token", ["value", "definition", "value"])
    roles("py", "def run(): return [token for x in seq if (token := x)]", "token", ["value", "definition"])
    roles("php", "<?php function run(){ $x = token(...); $y = C::token(...); token(...$args); }",
          "token", ["value", "member", "call"])
    roles("java", "class C { void run(){ try (C token = x) { consume(token); } "
          "if (o instanceof C token) consume(token); }}", "token", ["definition", "value"] * 2, "C.run")
    roles("cs", "class C { void run(){ foreach(var token in items) token(); }}",
          "token", ["definition", "call"], "C.run")
    roles("hs", "run (Just token) = token 1\n", "token", ["definition", "call"])
    roles("hs", "run x = case x of\n  Just token -> token 1\n", "token", ["definition", "call"])
    roles("hs", "run x = case x of\n  token -> token 1\n", "token", ["definition", "call"])
    roles("hs", "run x = (x :: Maybe Int)\n", "Maybe", ["value"])
    setter = "class Box; def foo=(x); @x=x; end; end"
    write(root, "setter.rb", setter)
    hit, = call(dict(operation="references", file="setter.rb", name="foo="))["evidence"]["references"]
    assert hit["role"] == "definition" and hit["range"] == span(setter, "foo="), hit
    roles("php", r"<?php namespace NS; function run(){ namespace\token(); \NS\token(); token(); }",
          "token", ["call"] * 3, "NS.run")
    for ext, src in [("swift", "func run() { (token)() }\n"), ("hs", "run a = (token) a\n")]:
        roles(ext, src, "token", ["call"])
    for op, decl, use in [("op", "x `op` y = x", "a `op` b"), ("%%", "(%%) x y = x", "a %% b")]:
        source = decl + "\nrun a b = " + use + "\n"
        write(root, "ops.hs", source)
        hits = call(dict(operation="references", file="ops.hs", name=op))["evidence"]["references"]
        assert [(r["role"], r["range"]) for r in hits] == [
            ("definition", span(source, op)), ("call", span(source, op, 1))], hits


def check_doc_markers(root, call):
    # The leading group crosses several cursor windows. Earlier comments,
    # unrelated items, blank lines and attributes delimit different groups.
    prefix = "/// Old\nfn old() {}\n/// Dropped\n\n"
    docs = "/// Details\n" * 1500
    source = prefix + docs + "#[inline]\nfn run() {}\n"
    write(root, "long.rs", source)
    result = call(dict(operation="outline", file="long.rs", documentation=True), "clipped")
    old, run = result["evidence"]["entries"]
    assert old["documentation"]["summary"] == "/// Old\n"
    assert run["documentation"]["range"] == span(source, docs) and run["documentation"]["summaryTruncated"]

    for ext in ("c", "cpp"):
        file = "shared." + ext
        text = "/// Shared\n/// Details"
        write(root, file, text + "\nint a = 1, *b, c;\nint d, e;\n")
        args = dict(operation="outline", file=file)
        entries = call(dict(args, documentation=True))["evidence"]["entries"]
        assert [e["documentation"].get("summary") for e in entries] == [text]*3 + [None]*2
        missing = call(dict(args, missingDocs=True))["evidence"]["entries"]
        assert missing == entries[3:]

    for ext, source, expected in [
        ("py", 'def run(): (r"raw")\ndef joined(): "a" "b"\n', ['r"raw"', None]),
        ("cpp", "//! Header\n//! More\nvoid run() {}\n/*! Note */\nvoid go() {}\n"
                "//!< trailing\nvoid plain() {}\n/*!< trailing */\nvoid raw() {}\n",
         ["//! Header\n//! More", "/*! Note */", None, None]),
        ("rs", '#[doc = "Summary"]\n#[inline]\nfn run() {}\n', ['#[doc = "Summary"]']),
        ("rs", '#[doc  = "Info"]\nfn run() {}\n#[doc(hidden)]\nfn hidden() {}\n', ['#[doc  = "Info"]', None]),
        ("cpp", '/// Attached\nextern "C" int run() {return 1;}\n/// Group\nextern "C" { void other() {} }\n',
         ["/// Attached", None]),
        ("go", "package demo\n// Group\ntype (\n // Foo docs\n Foo int\n // Bar docs\n Bar = bool\n Baz int\n)\n",
         ["// Foo docs", "// Bar docs", "// Group"]),
        ("go", "package demo\n//go:noinline\nfunc run() {}\n", [None]),
        ("rb", "#!/usr/bin/ruby\ndef run; end\n", [None]),
        ("hs", "-- | Operator\nop :: Int -> Int -> Int\nx `op` y = x\n", ["-- | Operator"] * 2),
    ]:
        file = "markers." + ext
        write(root, file, source)
        entries = call(dict(operation="outline", file=file, documentation=True))["evidence"]["entries"]
        assert [e["documentation"] for e in entries] == [
            dict(status="missing") if text is None else
            dict(status="present", summary=text, summaryTruncated=False, range=span(source, text),
                 summaryRange=span(source, text)) for text in expected], (file, entries)


def check_inspection(root, call, flags, fixtures):
    assert set(PARAMETERS) == {case[0] for case in fixtures.values()}
    check_roles(root, call)
    check_doc_markers(root, call)
    for language, (ext, source, kinds, qualified, _) in fixtures.items():
        file = "identifier." + ext
        write(root, file, source)
        refs = dict(operation="references", file=file)
        variable, = call(dict(refs, name=kinds["variable"]))["evidence"]["references"]
        assert variable["role"] == "definition" and variable["range"] == span(source, kinds["variable"]), (
            language, variable)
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
    limited = call(dict(operation="outline", file=file, documentation=True, maxDocBytes=4), "clipped")
    assert limited["limitsReached"] == ["maxDocBytes"]
    ok, = [e for e in limited["evidence"]["entries"] if e["qualifiedName"] == "Api.ok"]
    assert ok["documentation"] == dict(status="present", summary='"""', summaryTruncated=True,
                                        range=span(source, '"""\u03c0\r\nsecond"""'), summaryRange=span(source, '"""', 2))
    for literal in ['("help" # note\n    )', '( # note\n        ("help") # more\n    )', '("help") # note']:
        source = f"def good():\n    {literal}\n    pass\n"
        write(root, file, source)
        doc = call(dict(operation="outline", file=file, documentation=True))["evidence"]["entries"][0]["documentation"]
        assert doc["status"] == "present" and doc["range"] == span(source, '"help"')
        call(dict(defs, missingDocs=True), "empty")
    for value in ['"a" "b"', '"a", "b"', 'b"bytes"', 'f"value"', 't"{x}"', 'Tr"{x}"']:
        write(root, file, f"def missing():\n    ({value} # note\n    )\n")
        hit, = call(dict(defs, missingDocs=True))["evidence"]["items"][0]["matches"]
        assert hit["documentation"] == dict(status="missing")
    write(root, file, "def good(): pass\nif (\n")
    partial = call(dict(defs, documentation=True), "partial")
    assert partial["evidence"]["items"][0]["matches"][0]["documentation"]["status"] == "incomplete"
    assert not call(api, "partial")["evidence"]["entries"]
    write(root, file, "tag = 1\n")
    variable = dict(defs, documentation=True, kinds="variable", prefix="ta")
    assert call(variable)["evidence"]["items"][0]["matches"][0]["documentation"] == dict(status="unsupported")
    write(root, "docs.cpp", "int ignored; /// trailing\nvoid a() {}\n// unrelated\nvoid b() {}")
    undocumented, = call(dict(defs, file="docs.cpp", missingDocs=True))["evidence"]["items"]
    assert [hit["name"] for hit in undocumented["matches"]] == ["a", "b"]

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
    # Stopping at the match limit must retain a depth error in an earlier subtree.
    write(root, refs["file"], "("*300 + "token" + ")"*300 + "\ntoken\ntoken\n")
    deep = call(dict(refs, maxMatches=1), "partial")
    assert deep["limitsReached"] == ["analysis", "maxMatches"]
    assert deep["diagnostics"][0]["message"] == "Reference depth limit reached"
    # A full hit list still needs diagnostics from the complete declaration walk.
    write(root, refs["file"], "def first():\n    token()\n    token()\n\ndef other(): pass\ndef " + "a"*1025 + "(): pass\n")
    truncated = call(dict(refs, maxMatches=1), "partial")
    assert truncated["clipped"] and truncated["limitsReached"] == ["analysis", "maxMatches"]
    assert "1024" in truncated["diagnostics"][0]["message"]
    assert truncated["evidence"]["references"][0]["enclosing"] == "first"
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

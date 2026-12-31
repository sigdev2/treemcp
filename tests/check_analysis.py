"""Independent source metrics and static query explanation checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import wire_session, write


SCRIPT = "function run(x) { if (x) { while (x) {} } }"
FIXTURES = {
    "python": ("py", "# note\ndef run(x):\n    if x:\n        while x: pass  # x", 3, 1),
    "c": ("c", "// note\nvoid run(int x) { if (x) { while (x) {} } }", 1, 1),
    "cpp": ("cpp", "/* note */\nvoid run(int x) { if (x) { while (x) {} } }", 1, 1),
    "rust": ("rs", "// note\nfn run(x: bool) { if x { while x {} } }", 1, 1),
    "go": ("go", "package demo\n// note\nfunc run(x bool) { if x { for x {} } }\n", 1, 1),
    "java": ("java", "// note\nclass Box { void run(boolean x) { if (x) { while (x) {} } } }", 1, 2),
    "javascript": ("js", "// note\n" + SCRIPT, 1, 1),
    "typescript": ("ts", "// note\n" + SCRIPT, 1, 1),
    "tsx": ("tsx", "// note\n" + SCRIPT, 1, 1),
    "ruby": ("rb", "# note\ndef run(x); if x; while x; break; end; end; end", 1, 1),
    "kotlin": ("kts", "// note\nfun run(x: Boolean) { if (x) { while (x) {} } }\nrun(true)", 1, 1),
    "swift": ("swift", "/* note */\nfunc run(_ x: Bool) { if x { while x {} } }", 1, 1),
    "php": ("php", "<?php\n// note\nfunction run($x) { if ($x) { while ($x) {} } }", 1, 1),
    "haskell": ("hs", "-- note\nrun x = if x then (if x then 1 else 2) else 0\n", 1, 1),
    "zig": ("zig", "// note\nfn run(x: bool) void { if (x) { while (x) {} } }", 1, 1),
    "csharp": ("cs", "// note\nclass Box { void run(bool x) { if (x) { while (x) {} } } }", 1, 2),
}


# Label the decisions themselves. A correct sum can hide a missing decision
# offset by counting a default branch or the body of a nested callable.
SCRIPT_BRANCHES = """const run = (xs) => {
  for (const x of xs) { if (x) break; }
  try { do {} while (false); } catch (e) {}
  switch (xs) { case 1: break; default: break; }
  const nested = () => { if (xs) return 1; };
  return xs ? 1 : 0;
};"""
BRANCHES = {
    "python": ("""def f(x):
    try:
        if x: pass
        elif x: pass
    except Exception: pass
    match x:
        case 1: pass
        case _: pass
""", dict(if_statement=1, elif_clause=1, except_clause=1, case_clause=2), 2),
    "c": ("""int f(int x) {
        for (;;) { if (x) break; }
        do {} while (x);
        switch (x) { case 1: break; default: break; }
        return x ? 1 : 0;
    }""", dict(for_statement=1, if_statement=1, do_statement=1, case_statement=2, conditional_expression=1), 2),
    "cpp": ("""void f() {
        for (auto x : xs) { try {} catch (...) { if (x) break; } }
        auto nested = [] { if (true) return 1; };
    }""", dict(for_range_loop=1, catch_clause=1, if_statement=1), 3),
    "rust": ("""fn f() {
        for x in xs { loop { break; } }
        match v { 1 => true, _ => false };
        let nested = || { if x { return; } };
    }""", dict(for_expression=1, loop_expression=1, match_arm=2), 2),
    "go": ("""package p
func f(x any) {
    switch x { case 1: break; default: break }
    switch y := x.(type) { case int: if y > 0 { return } }
    g := func() { if true {} }
}
""", dict(expression_case=1, type_case=1, if_statement=1), 2),
    "java": ("""class C { int f(int x) {
        for (int y : ys) { if (y > 1) break; }
        try { do {} while (false); } catch (Exception e) {}
        switch (x) { case 1: break; default: break; }
        return x > 0 ? 1 : 0;
    }}""", dict(enhanced_for_statement=1, if_statement=1, do_statement=1, catch_clause=1,
                switch_label=2, ternary_expression=1), 2),
    **{lang: (SCRIPT_BRANCHES, dict(for_in_statement=1, if_statement=1, do_statement=1, catch_clause=1,
                                   switch_case=1, ternary_expression=1), 2)
       for lang in ("javascript", "typescript", "tsx")},
    "ruby": ("def f(x); x.each { |n| puts n if n }; unless x; a; end; end", dict(if_modifier=1, unless=1), 1),
    "kotlin": ("fun f(x: Int) = when(x) { 1 -> 2\n else -> 0 }", dict(when_entry=2), 1),
    "swift": ("func f(_ x: Bool) { guard x else { return }; let g = { if x {} }\n"
              "do { print(1) }\ndo { try read() } catch { print(error) }\n}",
              dict(guard_statement=1, catch_block=1), 1),
    "php": ("<?php function f($x) { $g = function() { if (true) {} }; return $x ? 1 : 0; }",
            dict(conditional_expression=1), 1),
    "haskell": ("f 0 = 1\nf x | x > 0 = 2\n    | otherwise = 3\n", dict(guards=2), 1),
    "zig": ("fn f() void { const v = leaf() catch 0; if (v > 0) { return; } }\ntest \"a\" { if (true) {} }",
            dict(catch_expression=1, if_statement=1), 1),
    "csharp": ("class C { int f(int x) { Action a = () => { if(true) {} }; return x > 0 ? 1 : 0; } }",
               dict(conditional_expression=1), 1),
}


def check(binary, root, request):
    def call(name, args):
        params = dict(args, projectRoot=str(root)) if name == "symbol_search" else args
        reply = request("tools/call", dict(name=name, arguments=params))
        cli = subprocess.check_output([binary, "--workspace-root", root, "call", name, "--args", "-"],
                                      input=json.dumps(args).encode(), timeout=30)
        assert cli == (reply["content"][0]["text"] + "\n").encode()
        assert json.loads(cli) == reply["structuredContent"]
        return reply["structuredContent"]

    def metrics(status="complete", **args):
        data = call("symbol_search", dict(operation="metrics", **args))
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (args, str(data)[:500])
        return data

    def validate(query, language="python", explain=True):
        return call("query_validate", dict(query=query, language=language, explain=explain))

    write(root, "Docs.hs", "module Docs where\n-- | The identity\nfoo x = x\n-- ordinary\n")
    counts = metrics(file="Docs.hs")["evidence"]["totals"]
    assert (counts["codeLines"], counts["commentLines"]) == (2, 2)

    languages = request("tools/call", dict(name="languages"))["structuredContent"]["languages"]
    assert set(FIXTURES) == {entry["id"] for entry in languages if "metrics" in entry["operations"]}
    for language, (ext, source, size, declarations) in FIXTURES.items():
        file = "example." + ext
        write(root, file, source)
        data = metrics(file=file, details=True)
        total = len(source.splitlines())
        assert data["plan"]["language"] == language
        assert data["evidence"]["totals"] == dict(totalLines=total, codeLines=total-1, commentLines=1, blankLines=0,
            functions=1, declarations=declarations, errorNodes=0, missingNodes=0, longestFunctionLines=size,
            maxComplexity=3, maxNesting=2), data
        function, = data["evidence"]["functions"]
        assert function["qualifiedName"] == ("Box.run" if language in ("java", "csharp") else "run")
        assert (function["lines"], function["complexity"], function["maxNesting"]) == (size, 3, 2)
        assert function["range"]["startRow"] == (2 if language in ("go", "php") else 1)
        breakdown = metrics(file=file, breakdown=True, minComplexity=3, minLines=size, minNesting=2)["evidence"]
        explained, = breakdown["functions"]
        reasons = explained.pop("breakdown")
        assert explained == function and reasons["base"] == 1 and sum(reasons["decisions"].values()) == 2
        assert breakdown["totals"] == data["evidence"]["totals"]
        branches, decisions, nesting = BRANCHES[language]
        complexity = 1 + sum(decisions.values())
        write(root, file, branches)
        evidence = metrics(file=file, details=True)["evidence"]
        details = [(f["qualifiedName"], f["complexity"], f["maxNesting"]) for f in evidence["functions"]]
        if language in ("javascript", "typescript", "tsx"):
            expected = [("run", complexity, nesting), ("run.nested", 2, 1)]
        else:
            expected = [("C.f" if language in ("java", "csharp") else "f", complexity, nesting)]
        assert details == expected and evidence["totals"]["functions"] == len(expected), (language, details)
        audit = metrics(file=file, breakdown=True)["evidence"]
        expected_breakdowns = [dict(base=1, decisions=decisions)]
        if language in ("javascript", "typescript", "tsx"):
            expected_breakdowns.append(dict(base=1, decisions=dict(if_statement=1)))
        actual_breakdowns = [f.pop("breakdown") for f in audit["functions"]]
        assert actual_breakdowns == expected_breakdowns, (language, actual_breakdowns, expected_breakdowns)
        assert audit == evidence
        for pattern in ("(_) @item", "_ @item"):
            explanation = validate(pattern, language)["explanation"]
            assert explanation["captureCount"] == 1 and not explanation["truncated"]
            assert explanation["patterns"] == [dict(startByte=0, captures=[dict(name="item", quantifier="one")],
                                                   predicates=[], warnings=["leadingWildcard"])], explanation
        invalid = validate("(unknown_node)", language)
        assert not invalid["valid"] and invalid["diagnostic"]["byteOffset"] == 1
        assert invalid == validate("(unknown_node)", language, False)

    # Pin the decision rules independently of the mixed fixtures above.
    for path, source, expected in [
        ("decisions.py", "def test(a, b):\n    if a and b or a: return 1\n", 2),
        ("decisions.py", "def read():\n    with open('x') as f: return f.read()\n", 1),
        ("decisions.go", "package demo\nfunc wait(ch chan int) { select { case <-ch: return; default: return } }\n", 1),
    ]:
        write(root, path, source)
        result = metrics(file=path, details=True)["evidence"]
        function, = result["functions"]
        assert function["complexity"] == result["totals"]["maxComplexity"] == expected
        assert function["maxNesting"] == expected - 1

    file = "src/a.py"
    args = dict(file=file, details=True)
    dry = metrics("planned", dryRun=True, **args)
    assert "scanned" not in dry and dry["plan"]["maxEntries"] == 256
    path = write(root, file, b"")
    zero = dict(totalLines=0, codeLines=0, commentLines=0, blankLines=0, functions=0, declarations=0,
                errorNodes=0, missingNodes=0)
    assert metrics(**args)["evidence"] == dict(totals=zero, functions=[])
    write(root, file, '# \u03c0\r\n \t\r\ndef outer():\n    def inner():\r\n        return 1 if ok else 2\n    return "#"  # tail')
    full = metrics(**args)
    assert full["plan"] == dry["plan"]
    assert json.loads(subprocess.check_output([binary, "--workspace-root", root, "search", "metrics",
                                              "--file", file, "--details"])) == full
    evidence = full["evidence"]
    assert evidence["totals"] == dict(zero, totalLines=6, blankLines=1, codeLines=4, commentLines=1, declarations=2,
                                      functions=2, longestFunctionLines=4, maxComplexity=2, maxNesting=1)
    assert [(f["qualifiedName"], f["lines"], f["complexity"], f["maxNesting"]) for f in evidence["functions"]] == [
        ("outer", 4, 1, 0), ("outer.inner", 2, 2, 1)]
    assert evidence["functions"][0]["range"]["startByte"] == 10
    clipped = metrics("clipped", maxEntries=1, **args)
    assert clipped["limitsReached"] == ["maxEntries"] and clipped["evidence"]["totals"] == evidence["totals"]
    assert clipped["evidence"]["functions"] == evidence["functions"][:1]
    write(root, "src/b.py", "def idle(): pass\n")
    scope = dict(language="python", scope=["src", file])
    data = metrics(**scope)
    assert data["scanned"] == dict(files=[file, "src/b.py"], filesRead=2, treeBuilds=2, filesTruncated=False)
    assert data["evidence"]["totals"] == dict(evidence["totals"], functions=3, declarations=3, totalLines=7, codeLines=5)
    assert data["evidence"]["files"][0] == dict(evidence["totals"], path=file)
    assert "functions" not in data["evidence"]
    assert metrics(**scope, exclude=["src/b.py"])["evidence"]["totals"] == evidence["totals"]
    assert metrics("empty", **scope, include=["*.rs"])["evidence"]["totals"] == zero
    partial = metrics("partial", **scope, maxFiles=1)
    assert partial["limitsReached"] == ["maxFiles"] and partial["evidence"]["totals"] == evidence["totals"]
    limited = metrics("partial", **scope, totalsOnly=True, maxFiles=1)
    assert limited["scanned"] == partial["scanned"] and limited["diagnostics"] == partial["diagnostics"]
    assert limited["evidence"] == {"totals": partial["evidence"]["totals"]}
    assert metrics("empty", **scope, totalsOnly=True, include=["*.rs"])["evidence"] == {"totals": zero}
    write(root, "mixed.c", '/* note\r\n\nend */ int x; // tail\r\n\t\nchar *s = "/*";\n// last')
    assert metrics(file="mixed.c")["evidence"]["totals"] == dict(zero, totalLines=6, commentLines=3, codeLines=2,
                                                                 blankLines=1, declarations=2)
    write(root, "missing.c", "int f(void) { return 1 }")
    missing = metrics("partial", file="missing.c")["evidence"]["totals"]
    assert missing["missingNodes"] == 1 and missing["errorNodes"] == 0
    write(root, file, "def broken(:\n")
    broken = metrics("partial", **args)
    counts = broken["evidence"]["totals"]
    assert broken["hasSyntaxErrors"] and counts["errorNodes"] + counts["missingNodes"] > 0 and broken["diagnostics"]
    write(root, file, "(" * 300 + "x" + ")" * 300)
    assert metrics("partial", **args)["limitsReached"] == ["analysis"]
    write(root, file, "def f(): pass\n" * 1100)
    dense = metrics("clipped", maxEntries=1024, **args)
    assert dense["evidence"]["totals"]["functions"] == 1100 and dense["limitsReached"] == ["functionBytes"]
    for index in range(410):
        write(root, f"many/long_file_name_{index:04}.py", "pass\n")
    many = metrics("clipped", scope="many", language="python", maxFiles=500)
    assert many["limitsReached"] == ["fileBytes"] and many["scanned"]["treeBuilds"] == 410
    assert len(many["evidence"]["files"]) < 410 and many["evidence"]["totals"] == dict(zero, codeLines=410, totalLines=410)
    compact = dict(scope="many", language="python", maxFiles=500, totalsOnly=True)
    totals = metrics(**compact)
    assert totals["plan"] == metrics("planned", **compact, dryRun=True)["plan"]
    assert totals["plan"]["fields"] == "totals" and not totals["limitsReached"]
    assert totals["scanned"] == many["scanned"] and totals["evidence"] == {"totals": many["evidence"]["totals"]}
    assert json.loads(subprocess.check_output([binary, "--workspace-root", root, "search", "metrics",
                      "--scope", "many", "--language", "python", "--max-files", "500", "--totals-only"])) == totals
    for invalid in (dict(file=file, totalsOnly=True), dict(compact, details=True), dict(compact, maxEntries=2)):
        metrics("invalid", **invalid)
        metrics("invalid", **invalid, dryRun=True)
    path.unlink()
    metrics("failed", **args)
    for bad in ({}, dict(file=file, scope="src"), dict(file="file.h"), dict(file="../outside.py"),
                dict(scope="src"), dict(file=file, maxEntries=1), dict(file=file, maxFiles=1),
                dict(**args, maxSignatureBytes=1), dict(**args, maxEntries=1025), dict(**args, kinds="function"),
                dict(**args, metric="cognitive"), dict(**args, name="x"), dict(**args, target="f"), dict(**args, startByte=0)):
        metrics("invalid", **bad)
    metrics("unsupported", language="other", file="x.txt")

    prefix = '; \u03c0\n((identifier) @x (#eq? @x "(_)") (#not-eq? @x "b") (#any-of? @x "a" "c"))\n'
    query = prefix + "(identifier) @x"
    assert validate(query, explain=False) == dict(valid=True, patternCount=2)
    result = validate(query)
    assert result == validate(query) and result["patternCount"] == 2
    info = result["explanation"]
    assert info["supportedPredicates"] == ["eq?", "not-eq?", "any-of?"] and info["captureCount"] == 1
    first, second = info["patterns"]
    assert first == dict(startByte=5, predicates=info["supportedPredicates"], warnings=[],
                         captures=[dict(name="x", quantifier="one")]), first
    assert second == dict(first, startByte=len(prefix.encode()), predicates=[])
    # Grouping and comments precede the root. A wildcard below a typed root
    # is not a leading wildcard. Capture bindings are local to each pattern.
    prefix = "(; π _\n (list (_) @child))\n"
    grouped = validate(prefix + "(; named wildcard\n (_) @wild)")["explanation"]
    assert grouped["captureCount"] == 2 and not grouped["truncated"]
    assert grouped["patterns"] == [
        dict(startByte=0, captures=[dict(name="child", quantifier="one")], predicates=[], warnings=[]),
        dict(startByte=len(prefix.encode()), captures=[dict(name="wild", quantifier="one")],
             predicates=[], warnings=["leadingWildcard"])]
    for child in ("(identifier)", "[(identifier) (integer)]", '"if"', "\f", "\v"):
        compact, = validate(f"(_{child}) @n")["explanation"]["patterns"]
        spaced, = validate(f"(_ {child}) @n")["explanation"]["patterns"]
        assert compact == spaced and "leadingWildcard" in compact["warnings"], compact
    repeated, = validate("((identifier) @x)+")["explanation"]["patterns"]
    assert "repeatedCapture" in repeated["warnings"] and repeated["captures"][0]["quantifier"] == "oneOrMore"
    assert "multipleRoots" in validate("((identifier) (identifier))")["explanation"]["patterns"][0]["warnings"]
    for invalid in ("(bad_node)", "(identifier", "; no pattern", '((identifier) @x (#match? @x ".*"))',
                    '((identifier) @x (#eq? @x))', '(identifier) @x (string) @y (#eq? @x @y)'):
        failure = validate(invalid)
        assert failure == validate(invalid, explain=False) and not failure["valid"] and "diagnostic" in failure
    wide = validate("(identifier) @x\n" * 70)
    assert wide["patternCount"] == 70 and len(wide["explanation"]["patterns"]) == 64 and wide["explanation"]["truncated"]
    for symbol, quantifier in (("?", "optional"), ("*", "zeroOrMore")):
        pattern, = validate(f"(list (identifier){symbol} @x)")["explanation"]["patterns"]
        assert pattern["captures"] == [dict(name="x", quantifier=quantifier)]
    many = validate("(module " + " ".join(f"(expression_statement) @x{i}" for i in range(70)) + ")")["explanation"]
    assert many["truncated"] and many["captureCount"] == 70 and len(many["patterns"][0]["captures"]) == 64
    many = validate("((identifier) @x " + '(#eq? @x "s") ' * 65 + ")")["explanation"]
    assert many["truncated"] and len(many["patterns"][0]["predicates"]) == 64
    large = validate("(identifier) @" + "s" * 65515)["explanation"]
    assert large["truncated"] and large["captureCount"] == 1 and not large["patterns"]
    for invalid in (dict(source="x"), dict(path=file), dict(workspaceId="unused"), dict(explain=1)):
        params = dict(language="python", query="(_)", explain=True)
        params.update(invalid)
        assert request("tools/call", dict(name="query_validate", arguments=params))["isError"]


if __name__ == "__main__":
    program = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as temp, wire_session(program, Path(temp)) as session:
        check(program, Path(temp), session[2])

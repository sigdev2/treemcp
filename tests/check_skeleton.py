"""Hand-labelled outlines for every grammar through persistent MCP and the CLI."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import span, wire_session, write


SENTINEL = "SKEL_BODY_ded27a"
PYTHON = '''@register("café")
class Écran(Base):
    """SKEL_BODY_ded27a"""
    @property
    @trace(
        enabled=True
    )
    async def lire(
        self, clé: str,  # SKEL_BODY_ded27a
        n: int = 2
    ) -> list[str]:
        """SKEL_BODY_ded27a"""
        if clé:
            def inner(x: str) -> str: return x
        return [inner(clé)] * n

def autre(): return "SKEL_BODY_ded27a"
'''.replace("\n", "\r\n")

CPP = '''namespace réseau {
template<class T>
class Box final : public Base<T> {
public:
    int état = SKEL_BODY_ded27a;
    Box() : état(SKEL_BODY_ded27a) {}
    auto get(
        T key
    ) const -> T;
    int get(int key) const;
    void reset() { SKEL_BODY_ded27a(); }
};
template<class T>
auto Box<T>::get(T key) const -> T {
    SKEL_BODY_ded27a();
    return key;
}
}
struct Vue; int lire(int); int lire(double);
'''


def entry(source, kind, name, qualified, parent, signature, first, last):
    return dict(kind=kind, name=name, qualifiedName=qualified, parent=parent, signature=signature,
                range=span(source, first, last=last), signatureTruncated=False)


def python_outline():
    return [
        entry(PYTHON, "class", "Écran", "Écran", None, '@register("café") class Écran(Base):',
              "@register", " * n"),
        entry(PYTHON, "function", "lire", "Écran.lire", 0,
              "@property @trace(enabled=True) async def lire(self, clé: str, n: int = 2) -> list[str]:",
              "@property", " * n"),
        entry(PYTHON, "function", "inner", "Écran.lire.inner", 1, "def inner(x: str) -> str:",
              "def inner", "return x"),
        entry(PYTHON, "function", "autre", "autre", None, "def autre():", "def autre", 'a"'),
    ]


def cpp_outline():
    return [
        entry(CPP, "namespace", "réseau", "réseau", None, "namespace réseau", "namespace", "key;\n}\n}"),
        entry(CPP, "class", "Box", "réseau::Box", 0, "template<class T> class Box final : public Base<T>",
              "template<class T>\nclass", "\n};"),
        entry(CPP, "field", "état", "réseau::Box::état", 1, "int état", "int état", ";"),
        entry(CPP, "function", "Box", "réseau::Box::Box", 1, "Box()", "Box()", "{}"),
        entry(CPP, "prototype", "get", "réseau::Box::get", 1, "auto get(T key) const -> T", "auto get", ";"),
        entry(CPP, "prototype", "get", "réseau::Box::get", 1, "int get(int key) const", "int get", ";"),
        entry(CPP, "function", "reset", "réseau::Box::reset", 1, "void reset()", "void reset", "}"),
        entry(CPP, "function", "get", "réseau::Box<T>::get", 0,
              "template<class T> auto Box<T>::get(T key) const -> T", "template<class T>\nauto", "\n}"),
        entry(CPP, "struct", "Vue", "Vue", None, "struct Vue", "struct Vue", "Vue"),
        entry(CPP, "prototype", "lire", "lire", None, "int lire(int)", "int lire(int)", ";"),
        entry(CPP, "prototype", "lire", "lire", None, "int lire(double)", "int lire(double)", ";"),
    ]


def other_outlines():
    source = "# π\r\nmodule M\nclass Box\n def self.ready?(); SKEL_BODY_ded27a(); end\nend\nend"
    yield "ruby", source, [
        entry(source, "module", "M", "M", None, "module M", "module M", "\nend\nend"),
        entry(source, "class", "Box", "M.Box", 0, "class Box", "class Box", "\nend"),
        entry(source, "function", "ready?", "M.Box.ready?", 1, "def self.ready?()", "def self", "end"),
    ]
    source = "// π\r\ndata class Box(val x: Int) { fun run() { SKEL_BODY_ded27a() } }"
    yield "kotlin", source, [
        entry(source, "class", "Box", "Box", None, "data class Box(val x: Int)", "data", "} }"),
        entry(source, "function", "run", "Box.run", 0, "fun run()", "fun run", "}"),
    ]
    source = "// π\r\nextension Box { func run(_ n: Int) async { SKEL_BODY_ded27a() } }"
    yield "swift", source, [
        entry(source, "extension", "Box", "Box", None, "extension Box", "extension", "} }"),
        entry(source, "function", "run", "Box.run", 0, "func run(_ n: Int) async", "func run", "}"),
    ]
    source = "<b>π</b>\r\n<?php trait Box { public static function run() { SKEL_BODY_ded27a(); } }"
    yield "php", source, [
        entry(source, "trait", "Box", "Box", None, "trait Box", "trait", "} }"),
        entry(source, "function", "run", "Box.run", 0, "public static function run()", "public", "}"),
    ]
    source = "-- π\r\nrun :: Int -> Int\nrun 0 = 1\nrun x = local x where local y = SKEL_BODY_ded27a y"
    yield "haskell", source, [
        entry(source, "prototype", "run", "run", None, "run :: Int -> Int", "run ::", "-> Int"),
        entry(source, "function", "run", "run", None, "run 0", "run 0", "ded27a y"),
        entry(source, "function", "local", "run.local", 1, "local y", "local y", "ded27a y"),
    ]
    source = '// π\r\nconst Box = struct { pub fn run() void { SKEL_BODY_ded27a(); } };\ntest "api" { run(); }'
    yield "zig", source, [
        entry(source, "struct", "Box", "Box", None, "const Box = struct", "const", "};"),
        entry(source, "function", "run", "Box.run", 0, "pub fn run() void", "pub fn", "}"),
        entry(source, "test", '"api"', '"api"', None, 'test "api"', "test", "}"),
    ]
    source = "// π\r\nnamespace A;\npartial class Box { void run<T>() { SKEL_BODY_ded27a(); } }"
    yield "csharp", source, [
        entry(source, "namespace", "A", "A", None, "namespace A", "namespace", "} }"),
        entry(source, "class", "Box", "A.Box", 0, "partial class Box", "partial", "} }"),
        entry(source, "function", "run", "A.Box.run", 1, "void run<T>()", "void run", "}"),
    ]
    # The multibyte prefix makes character offsets wrong even for ASCII names.
    prefix = "// π\r\n"
    source = prefix + """typedef unsigned Count;
struct Box { Count value; };
int calc(Count n);
static int run(Count n) { int local = n; return SKEL_BODY_ded27a; }
"""
    yield "c", source, [
        entry(source, "alias", "Count", "Count", None, "typedef unsigned Count", "typedef", ";"),
        entry(source, "struct", "Box", "Box", None, "struct Box", "struct Box", "}"),
        entry(source, "field", "value", "Box::value", 1, "Count value", "Count value", ";"),
        entry(source, "prototype", "calc", "calc", None, "int calc(Count n)", "int calc", ";"),
        entry(source, "function", "run", "run", None, "static int run(Count n)", "static int", "}"),
    ]

    source = prefix + """pub mod store {
    pub trait View { fn show(&self); }
    pub struct Box { value: i32 }
    impl View for Box {
        fn show(&self) { SKEL_BODY_ded27a(); }
    }
}
"""
    yield "rust", source, [
        entry(source, "module", "store", "store", None, "pub mod store", "pub mod", "\n}"),
        entry(source, "trait", "View", "store::View", 0, "pub trait View", "pub trait", "}"),
        entry(source, "prototype", "show", "store::View::show", 1, "fn show(&self);", "fn show", ";"),
        entry(source, "struct", "Box", "store::Box", 0, "pub struct Box", "pub struct", "}"),
        entry(source, "impl", "Box", "store::Box", 0, "impl View for Box", "impl View", "\n    }"),
        entry(source, "function", "show", "store::Box::show", 4, "fn show(&self)", "fn show(&self) {", "}"),
    ]

    source = prefix + """export class Box {
  view() { return <i>SKEL_BODY_ded27a</i>; }
}
const run = (x) => x.view();
"""
    yield "javascript", source, [
        entry(source, "class", "Box", "Box", None, "export class Box", "export class", "\n}"),
        entry(source, "function", "view", "Box.view", 0, "view()", "view()", "}"),
        entry(source, "function", "run", "run", None, "run = (x) =>", "run =", "x.view()"),
    ]

    source = prefix + """export interface Box { view(x: number): string; }
export type Key = string;
export const run = (box: Box) => box.view(SKEL_BODY_ded27a);
"""
    yield "typescript", source, [
        entry(source, "interface", "Box", "Box", None, "export interface Box", "export interface", "}"),
        entry(source, "prototype", "view", "Box.view", 0, "view(x: number): string", "view(", "string"),
        entry(source, "type", "Key", "Key", None, "export type Key = string;", "export type", ";"),
        entry(source, "function", "run", "run", None, "run = (box: Box) =>", "run =", "SKEL_BODY_ded27a)"),
    ]

    source = prefix + """type Props = { label: string };
export function View({label}: Props) { return <i title={label}>SKEL_BODY_ded27a</i>; }
"""
    yield "tsx", source, [
        entry(source, "type", "Props", "Props", None, "type Props = { label: string };", "type Props", ";"),
        entry(source, "function", "View", "View", None, "export function View({label}: Props)", "export", "; }"),
    ]

    source = prefix + """package store
type Box struct { Value int }
func (b *Box) Run(n int) int { return b.Value + SKEL_BODY_ded27a }
func Open() *Box { return &Box{} }
"""
    yield "go", source, [
        entry(source, "type", "Box", "Box", None, "Box struct ...", "Box struct", "}"),
        entry(source, "function", "Run", "Box.Run", None, "func (b *Box) Run(n int) int", "func (b", "}"),
        entry(source, "function", "Open", "Open", None, "func Open() *Box", "func Open", "{} }"),
    ]

    source = prefix + """class Box {
    Box(int n) { this.n = n; }
    int n;
    static class View { void run() { SKEL_BODY_ded27a(); } }
}
"""
    yield "java", source, [
        entry(source, "class", "Box", "Box", None, "class Box", "class Box", "\n}"),
        entry(source, "function", "Box", "Box.Box", 0, "Box(int n)", "Box(int", "}"),
        entry(source, "class", "View", "Box.View", 0, "static class View", "static class", "} }"),
        entry(source, "function", "run", "Box.View.run", 2, "void run()", "void run", "}"),
    ]


def check(program, root, request, sizes):
    tool = next(t for t in request("tools/list", {})["tools"] if t["name"] == "symbol_search")
    entries = tool["outputSchema"]["properties"]["evidence"]["properties"]["entries"]
    kinds = set(entries["items"]["properties"]["kind"]["enum"])

    def call(args, status="complete"):
        args = dict(args, operation="outline")
        result = request("tools/call", dict(name="symbol_search", arguments=dict(args, projectRoot=str(root))))
        cli = subprocess.run([program, "--workspace-root", root, "call", "symbol_search", "--args", "-"],
                             input=json.dumps(args).encode(), capture_output=True, timeout=20)
        assert SENTINEL not in json.dumps(result) and SENTINEL.encode() not in cli.stdout + cli.stderr
        assert not result.get("isError") and cli.returncode == 0 and not cli.stderr, (args, result, cli)
        payload = result["content"][0]["text"].encode()
        assert payload + b"\n" == cli.stdout and json.loads(payload) == result["structuredContent"]
        assert sizes[-1] <= 1024 * 1024
        data = result["structuredContent"]
        assert all(item["kind"] in kinds for item in data.get("evidence", {}).get("entries", [])), data
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (args, data)
        if status in ("invalid", "unsupported", "failed"):
            assert data["message"] and "evidence" not in data
        elif status != "partial":
            assert not data["hasSyntaxErrors"] and data["clipped"] == (status == "clipped")
        return data

    path = "sélection.sample"
    base = dict(language="python", file=path)
    cases = [("python", PYTHON, python_outline()), ("cpp", CPP, cpp_outline()), *other_outlines()]
    languages = request("tools/call", {"name": "languages"})["structuredContent"]["languages"]
    assert {case[0] for case in cases} == {lang["id"] for lang in languages}
    for language, source, expected in cases:
        args = dict(base, language=language)
        target = write(root, path, source)
        actual = call(args)
        assert actual["evidence"]["entries"] == expected, (language, actual)
        exact = call(dict(args, maxEntries=len(expected)))
        assert exact["evidence"] == actual["evidence"]
        short = call(dict(args, maxEntries=len(expected)-1), "clipped")
        assert short["evidence"]["entries"] == expected[:-1] and short["limitsReached"] == ["maxEntries"]
        target.write_bytes(b"")
        assert call(args, "empty")["evidence"]["entries"] == []
        target.unlink()
        call(args, "failed")
    # Combining equations is bounded even when the result would have a
    # single entry. The range cannot be considered exhaustive at the cap.
    write(root, path, "f 0 = 1\n" * 4097)
    limited = call(dict(base, language="haskell"), "partial")
    assert "analysis" in limited["limitsReached"] and not limited["absenceSupported"]
    write(root, path, "def café(): pass\n")
    assert "python, cpp" in call(dict(base, language="unknown"), "unsupported")["message"]
    for bad in [{}, {"language": "cpp"}, {"file": path}, dict(base, source="pass"),
                dict(base, scope=["."]), dict(base, file="../up"), dict(base, file=str(root / path)),
                dict(base, maxEntries=0), dict(base, maxEntries=1025), dict(base, maxSignatureBytes=0),
                dict(base, maxSignatureBytes=2049), dict(base, maxSignatureBytes=3.5), dict(base, extra=True)]:
        call(bad, "invalid")
    for limit in (7, 8, 9, 12):
        result = call(dict(base, maxSignatureBytes=limit), "clipped" if limit < 12 else "complete")
        item, = result["evidence"]["entries"]
        assert item["signature"] == "def café():".encode()[:limit].decode(errors="ignore")
        assert result["clipped"] == item["signatureTruncated"] == (limit < 12)
        assert item["name"] == "café"

    write(root, path, "def ok(): pass\nvalue = )\n")
    result = call(base, "partial")
    assert result["hasSyntaxErrors"] and not result["clipped"]
    assert [item["name"] for item in result["evidence"]["entries"]] == ["ok"]

    # Both local names fit. The qualified name crosses the UTF-8 limit by one byte.
    owner = "\u754c" * 300
    for width, status in ((123, "complete"), (124, "partial")):
        name = "a" * width
        write(root, path, f"class {owner}:\n    def {name}(self): pass\n")
        result = call(dict(base, maxSignatureBytes=2048), status)
        expected = [owner, owner + "." + name] if status == "complete" else [owner]
        assert [item["qualifiedName"] for item in result["evidence"]["entries"]] == expected
        if status == "partial":
            assert not result["hasSyntaxErrors"] and "1024" in result["diagnostics"][0]["message"]

    # The pinned C++ parser inserts a zero-width type before this braced default.
    write(root, path, "void setup(Config options = {}, int n = 1) { SKEL_BODY_ded27a(); }")
    result = call(dict(base, language="cpp"), "partial")
    assert result["hasSyntaxErrors"] and not result["clipped"]
    assert result["evidence"]["entries"][0]["signature"] == "void setup(Config options = {}, int n = 1)"

    write(root, path, "namespace n {" * 55 + "void deep(){}" + "}" * 55 + "\nvoid later(){}")
    result = call(dict(base, language="cpp"), "partial")
    assert not result["clipped"] and not result["hasSyntaxErrors"]
    assert result["evidence"]["entries"][-1]["qualifiedName"] == "later"

    write(root, path, "def " + "a" * 1025 + "(): pass\ndef ok(): pass\n")
    result = call(base, "partial")
    assert not result["clipped"] and not result["hasSyntaxErrors"]
    assert [item["name"] for item in result["evidence"]["entries"]] == ["ok"]

    write(root, path, "def f(x=lambda: SKEL_BODY_ded27a): pass\n")
    assert call(base)["evidence"]["entries"][0]["signature"] == "def f(x=...):"
    write(root, path, """namespace a::b {
struct S { int x, *y; int (*cb)(int); ~S() = default; };
using Name = int;
const int &get(int n = [] { return SKEL_BODY_ded27a; }()) { return n; }
void f(int), f(double);
}""")
    result = call(dict(base, language="cpp"))
    entries = result["evidence"]["entries"]
    assert [(e["kind"], e["signature"]) for e in entries] == [
        ("namespace", "namespace a::b"), ("struct", "struct S"), ("field", "int x"), ("field", "int *y"),
        ("field", "int (*cb)(int)"), ("function", "~S() = default;"), ("alias", "using Name = int;"),
        ("function", "const int &get(int n = ...())"), ("prototype", "void f(int)"), ("prototype", "void f(double)")]
    assert entries[-1]["qualifiedName"] == entries[-2]["qualifiedName"] == "a::b::f"
    assert entries[-2]["range"]["startByte"] < entries[-1]["range"]["startByte"]

    write(root, path, "struct Inner { int field; } value;")
    entries = call(dict(base, language="cpp"))["evidence"]["entries"]
    assert [(item["name"], item["range"]["startByte"]) for item in entries] == [
        ("Inner", 0), ("field", 15), ("value", 28)]

    write(root, path, "def hidden(): pass")
    ignore = write(root, ".gitignore", "*.sample\n")
    call(base, "failed")
    ignore.unlink()

    # Force the serialized entry budget independently of both configurable limits.
    write(root, path, "".join(f'def f{i}(x=' + repr('"' * 512) + '): pass\n' for i in range(400)))
    args = dict(base, maxEntries=1024, maxSignatureBytes=2048)
    result = call(args, "clipped")
    assert result["limitsReached"] == ["outputBytes"]
    assert 0 < len(result["evidence"]["entries"]) < 400 and not any(e["signatureTruncated"] for e in result["evidence"]["entries"])
    assert call(args, "clipped") == result
    size = sum(len(json.dumps(e, separators=(",", ":")).encode()) + 1 for e in result["evidence"]["entries"])
    assert 238 * 1024 < size <= 240 * 1024


if __name__ == "__main__":
    executable = Path(sys.argv[1]).resolve()
    reply_sizes = []
    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory) / "project"
        workspace.mkdir()
        with wire_session(executable, workspace.parent, "--workspace-mode", "multi-project", reply_sizes=reply_sizes) as session:
            check(executable, workspace, session[2], reply_sizes)

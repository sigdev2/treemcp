"""Independent Python and C++ outlines through a persistent MCP session and the CLI."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_workspace import wire_session, write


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
    """Use literal source boundaries, independent of the parser and its coordinates."""
    data = source.encode()
    start = data.index(first.encode())
    end = data.index(last.encode(), start) + len(last.encode())
    span = {}
    for prefix, pos in (("start", start), ("end", end)):
        span[prefix + "Byte"] = pos
        span[prefix + "Row"] = data.count(b"\n", 0, pos)
        span[prefix + "Column"] = pos - data.rfind(b"\n", 0, pos) - 1
    return dict(kind=kind, name=name, qualifiedName=qualified, parent=parent, signature=signature,
                range=span, signatureTruncated=False)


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


def check(program, root, request, sizes):
    def call(args, reject=False):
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
        if reject:
            assert data["status"] in ("invalid", "failed", "unsupported"), (args, data)
            if args.get("language") == "unknown":
                assert "python, cpp" in data["message"]
            return
        assert data["status"] in ("complete", "empty", "partial", "clipped"), data
        return data

    path = "sélection.sample"
    base = dict(language="python", file=path)
    for language, source, expected in [("python", PYTHON, python_outline()), ("cpp", CPP, cpp_outline())]:
        args = dict(base, language=language)
        target = write(root, path, source)
        actual = call(args)
        assert actual["evidence"]["entries"] == expected and actual["status"] == "complete", actual
        exact = call(dict(args, maxEntries=len(expected)))
        assert exact["evidence"] == actual["evidence"] and exact["status"] == "complete"
        short = call(dict(args, maxEntries=2))
        assert short["evidence"]["entries"] == expected[:2] and short["status"] == "clipped"
        target.write_bytes(b"")
        empty = call(args)
        assert empty["evidence"]["entries"] == [] and empty["status"] == "empty"
        target.unlink()
        call(args, reject=True)
    write(root, path, "def café(): pass\n")
    for bad in [{}, {"language": "cpp"}, {"file": path}, dict(base, language="unknown"), dict(base, source="pass"),
                dict(base, scope=["."]), dict(base, file="../up"), dict(base, file=str(root / path)),
                dict(base, maxEntries=0), dict(base, maxEntries=1025), dict(base, maxSignatureBytes=0),
                dict(base, maxSignatureBytes=2049), dict(base, maxSignatureBytes=3.5), dict(base, extra=True)]:
        call(bad, reject=True)
    for limit in (7, 8, 9, 12):
        result = call(dict(base, maxSignatureBytes=limit))
        item, = result["evidence"]["entries"]
        assert item["signature"] == "def café():".encode()[:limit].decode(errors="ignore")
        assert result["clipped"] == item["signatureTruncated"] == (limit < 12)
        assert result["status"] != "partial" and item["name"] == "café"

    write(root, path, "def ok(): pass\nvalue = )\n")
    result = call(base)
    assert result["hasSyntaxErrors"] and not result["clipped"] and result["status"] == "partial"
    assert [item["name"] for item in result["evidence"]["entries"]] == ["ok"]

    # The pinned C++ parser inserts a zero-width type before this braced default.
    write(root, path, "void setup(Config options = {}, int n = 1) { SKEL_BODY_ded27a(); }")
    result = call(dict(base, language="cpp"))
    assert result["hasSyntaxErrors"] and result["status"] == "partial" and not result["clipped"]
    assert result["evidence"]["entries"][0]["signature"] == "void setup(Config options = {}, int n = 1)"

    write(root, path, "namespace n {" * 55 + "void deep(){}" + "}" * 55 + "\nvoid later(){}")
    result = call(dict(base, language="cpp"))
    assert result["status"] == "partial" and not result["clipped"] and not result["hasSyntaxErrors"]
    assert result["evidence"]["entries"][-1]["qualifiedName"] == "later"

    write(root, path, "def " + "a" * 1025 + "(): pass\ndef ok(): pass\n")
    result = call(base)
    assert result["status"] == "partial" and not result["clipped"] and not result["hasSyntaxErrors"]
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
    assert result["status"] == "complete" and not result["hasSyntaxErrors"]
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
    call(base, reject=True)
    ignore.unlink()

    # Force the serialized entry budget independently of both configurable limits.
    write(root, path, "".join(f'def f{i}(x=' + repr('"' * 512) + '): pass\n' for i in range(400)))
    args = dict(base, maxEntries=1024, maxSignatureBytes=2048)
    result = call(args)
    assert result["clipped"] and result["status"] == "clipped" and not result["hasSyntaxErrors"]
    assert 0 < len(result["evidence"]["entries"]) < 400 and not any(e["signatureTruncated"] for e in result["evidence"]["entries"])
    assert call(args) == result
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

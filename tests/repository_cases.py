"""Static file relationships and independently counted map fixtures."""

from check_workspace import span, write


def check_repository(root, call, flags, fixtures):
    survey = dict(operation="repository_map", scope="all")
    graph = dict(operation="dependencies", scope="all")
    tokens = dict(php="Lib\\Tool", kotlin="api.X", haskell="Lib", csharp="Lib.Tool")
    counts = dict(c=3, cpp=4, csharp=3, go=2, haskell=2, java=3, javascript=2, kotlin=3, php=3, python=2,
                  ruby=2, rust=3, swift=3, tsx=3, typescript=3, zig=2)
    for lang, (ext, source, kinds, *_) in fixtures.items():
        file = "all/demo." + ext
        write(root, file, source)
        spelling = tokens.get(lang, kinds["import"])
        hit, = call(dict(graph, file=file, language=lang))["evidence"]["imports"]
        assert hit["range"] == span(source, spelling) and hit["spelling"] == spelling, hit
        assert hit["source"] == file and "destination" not in hit
        assert hit["resolution"] == ("unresolved" if lang in ("cpp", "zig") else "external")
    write(root, "all/ignored.txt", "class Fake { }")
    write(root, "all/.gitignore", "vendor/\n")
    write(root, "all/vendor/shadow.py", "def main(): pass")
    result = call(dict(survey, scope=["all", "all/demo.py", "all"]))
    inventory = result["evidence"]["inventory"]
    assert inventory["static"] and inventory["files"] == inventory["importCount"] == 16
    assert inventory["declarations"] == sum(counts.values())
    assert inventory["languages"] == [dict(language=k, files=1, declarations=v) for k, v in sorted(counts.items())]
    assert result["scanned"]["filesRead"] == result["scanned"]["treeBuilds"] == 16
    assert call(survey) == flags("repository_map", "--scope", "all")
    assert call(dict(survey, scope="all/ignored.txt"), "empty")["evidence"]["inventory"]["files"] == 0
    write(root, "all/shared.h", "int main(void) { return 0; }\n")
    for language in ("cpp", "c", None):
        options = dict(language=language) if language else {}
        row = call(dict(survey, scope="all/shared.h", **options))["evidence"]["inventory"]
        assert row["languages"] == [dict(language=language or "cpp", files=1, declarations=1)]
    check_routes(root, call, flags)
    check_languages(root, call)
    check_resolution(root, call)
    check_limits(root, call)


def check_routes(root, call, flags):
    start, relay, core = "app/main.ts", "app/lib/api.ts", "app/lib/core.ts"
    sources = {
        start: '// \u03c0\r\n/* \u03bb */ import {f as go} from "./lib/api";\r\nimport type {T} from "./lib/core";\r\n'
               'import "./setup";\nimport "pkg";\nimport "./missing";\nimport "./dual";\n'
               'import {type X} from "./lib/core";\nexport function main() { go(); }\n',
        relay: 'export {f} from "./core";\nexport type {T} from "./core";\n',
        core: 'import "../main";\nexport function f() {}\n',
        "app/mirror/api.ts": 'export function f() {}\n',
        "app/dual.ts": '', "app/dual.tsx": '', "app/setup.js": 'function main() {}\n',
        "app/other.py": "def main(): pass\n",
    }
    for path, source in sources.items():
        write(root, path, source)
    args = dict(operation="dependencies", file=start, scope=["app", start, "app/lib"])
    data = call(args)
    assert data["plan"] == call(dict(args, dryRun=True), "planned")["plan"]
    assert data["plan"]["direction"] == "forward" and data["plan"]["depth"] == 1
    assert data["scanned"]["treeBuilds"] == data["scanned"]["filesRead"] == len(sources)
    assert data["evidence"]["modules"] == [
        dict(path=p, language=lang, hops=int(i > 0)) for i, (p, lang) in enumerate(
            [(start, "typescript"), (relay, "typescript"), (core, "typescript"), ("app/setup.js", "javascript")])]
    sites = data["evidence"]["imports"]
    assert [s.get("destination", s["resolution"]) for s in sites] == [
        relay, core, "app/setup.js", "external", "unresolved", "ambiguous", core]
    for i, name in enumerate(("lib/api", "lib/core", "setup", "pkg", "missing", "dual", "lib/core")):
        token = '"pkg"' if name == "pkg" else f'"./{name}"'
        assert sites[i]["range"] == span(sources[start], token, int(i == 6))
        assert sites[i]["spelling"] == token and sites[i]["source"] == start
        assert sites[i]["typeOnly"] == (i in (1, 6)) and sites[i]["sideEffect"] == (2 <= i <= 5)
    full = call(dict(args, depth=8))["evidence"]
    assert len(full["modules"]) == 4 and len(full["imports"]) == 10
    assert [s["kind"] for s in full["imports"][7:]] == ["reexport", "reexport", "import"]
    assert full["imports"][8]["typeOnly"] and full["imports"][-1]["destination"] == start
    assert call(dict(args, language="typescript"))["evidence"]["imports"][5]["destination"] == "app/dual.ts"
    assert call(dict(args, include=["*.ts"], exclude=["app/lib/**"]))["evidence"]["imports"][0]["resolution"] == "unresolved"
    trace = dict(args, scope="app", file=relay, destination=start)
    assert not call(trace)["evidence"]["pathFound"]
    path = call(dict(trace, depth=2))
    assert path == flags("dependencies", "--file", relay, "--scope", "app", "--destination", start, "--depth", "2")
    assert path["evidence"]["edgePath"] == [0, 2] and path["evidence"]["pathFound"]
    reverse = call(dict(args, direction="reverse", destination=relay))["evidence"]
    assert not reverse["pathFound"] and reverse["imports"][0]["source"] == core
    reverse = call(dict(args, direction="reverse", destination=relay, depth=2))["evidence"]
    assert reverse["edgePath"] == [0, 3] and reverse["imports"][3]["destination"] == core
    assert call(dict(args, destination=start))["evidence"]["pathFound"]
    assert call(dict(args, destination="app/gone.ts"), "partial")["diagnostics"]
    for limit in ("maxNodes", "maxEdges"):
        cut = call(dict(args, **{limit: 1}), "clipped")
        assert cut["limitsReached"] == [limit]
        assert len(cut["evidence"]["imports"]) == int(limit == "maxEdges")
    survey = dict(operation="repository_map", scope="app")
    inventory = call(survey)["evidence"]["inventory"]
    assert inventory["files"] == 8 and inventory["declarations"] == 5
    assert inventory["importCount"] == 10 and inventory["resolvedImportCount"] == 7
    assert [d["files"] for d in inventory["directories"]] == [5, 2, 1]
    assert [e["path"] for e in inventory["entryPoints"]] == [start, "app/other.py", "app/setup.js"]
    assert inventory["entryPoints"][0]["range"] == span(sources[start], "main")
    ranks = inventory["frequentlyReferenced"]
    assert [(r["path"], r["importers"]) for r in ranks] == [(core, 2), (relay, 1), (start, 1), ("app/setup.js", 1)]
    assert ranks[0]["example"]["source"] == relay
    clipped = call(dict(survey, maxEntries=1), "clipped")["evidence"]["inventory"]
    for key, value in inventory.items():
        assert clipped[key] == (value[:1] if key in ("directories", "entryPoints", "frequentlyReferenced") else value)
    cut = call(dict(args, maxFiles=1), "partial")
    assert cut["scanned"]["files"] == [start] and cut["limitsReached"] == ["maxFiles"]
    assert not cut["clipped"] and cut["diagnostics"][0]["path"] == "app/dual.ts"
    write(root, start, 'import "./lib/core";\n')
    changed = call(survey)["evidence"]["inventory"]
    assert changed["importCount"] == 4 and changed["entryPointCount"] == 2
    assert call(args)["evidence"]["imports"][0]["destination"] == core
    (root / core).unlink()
    assert call(args)["evidence"]["imports"][0]["resolution"] == "unresolved"
    after_delete = call(survey)["evidence"]["inventory"]
    assert after_delete["files"] == 7 and after_delete["resolvedImportCount"] == 0
    assert after_delete["frequentlyReferenced"] == []
    write(root, start, "")
    call(args, "empty")
    (root / start).unlink()
    call(args, "failed")


def check_languages(root, call):
    write(root, "python/main.py", "from pkg import a as one, b as two, value\n")
    write(root, "pkg/a.py", "")
    write(root, "pkg/b.py", "")
    args = dict(operation="dependencies", file="python/main.py", scope="pkg")
    assert [s["destination"] for s in call(args)["evidence"]["imports"]] == ["pkg/a.py", "pkg/b.py"]
    write(root, "pkg/__init__.py", "value = 1\n")
    origin, = call(args)["evidence"]["imports"]
    assert origin["destination"] == "pkg/__init__.py" and origin["spelling"] == "pkg"

    # Canonical lookup keys must not change the spelling or byte range on the wire.
    source = ("from pkg . a import foo as f\nimport pkg . \\\n    b as other\n"
              "from . . pkg . a import foo\n")
    write(root, args["file"], source)
    sites = call(args)["evidence"]["imports"]
    assert [s.get("destination") for s in sites] == ["pkg/a.py", "pkg/b.py", "pkg/a.py"]
    for site, spelling in zip(sites, ["pkg . a", "pkg . \\\n    b", ". . pkg . a"]):
        assert site["spelling"] == spelling and site["range"] == span(source, spelling)

    # The directory of a root file has no trailing slash to strip.
    write(root, "main.go", 'package main\nimport _ "lib"\nfunc main() {}\n')
    write(root, "lib/lib.go", "package lib\n")
    scope = ["main.go", "lib/lib.go"]
    inventory = call(dict(operation="repository_map", scope=scope))["evidence"]["inventory"]
    assert [row["path"] for row in inventory["directories"]] == [".", "lib"]
    link, = call(dict(operation="dependencies", file="main.go", scope=scope))["evidence"]["imports"]
    assert link["destination"] == "lib/lib.go"

    targets = {
        "py": ("from . import lib as m\nimport pkg.lib as other\n", "pkg/lib.py", "def f(): pass"),
        "c": ('#include "lib.h"\n', "pkg/lib.h", "int f(void);"),
        "cpp": ('#include "lib.h"\n', "pkg/lib.h", "int f(void);"),
        "rb": ("require_relative 'lib'\n", "pkg/lib.rb", "def f; end"),
        "zig": ('const x = @import("lib.zig");', "pkg/lib.zig", "pub fn f() void {}"),
        "kt": ("import pkg.f as g\n", "pkg/lib.kt", "package pkg\nfun f() {}\n"),
        "java": ("import pkg.Lib;\n", "pkg/Lib.java", "package pkg;\nclass Lib {}"),
        "hs": ("module App where\nimport qualified Lib as L\n", "pkg/Lib.hs", "module Lib where\nf = 1\n"),
        "php": ("<?php use P\\Lib as L;", "pkg/lib.php", "<?php namespace P; class Lib {}"),
        "cs": ("using L = P.Lib;", "pkg/lib.cs", "namespace P { class Lib { static void Main() {} } }"),
        "rs": ("mod lib;\nuse crate::lib::f as g;\n", "pkg/lib.rs", "pub fn f() {}"),
        "go": ('package app\nimport _ "pkg/lib"\n', "pkg/lib/run.go", "package lib\n"),
    }
    for ext, (source, target, body) in targets.items():
        file = "pkg/app." + ext
        write(root, file, source)
        write(root, target, body)
        data = call(dict(operation="dependencies", file=file, scope=[file, target]))["evidence"]
        assert len(data["imports"]) == (2 if ext in ("py", "rs") else 1), data
        assert all(i.get("destination") == target for i in data["imports"]), data
        assert len(data["modules"]) == 2 and data["imports"][0]["sideEffect"] == (ext == "go")

    # Import and package keys ignore layout, but evidence retains the exact source spelling.
    for package, imported in [("a . b", "a.b.A"), ("a. /* part */ b", "a.b.A"),
                              ("a.b", "a . b . A"), ("a.b", "a.b. /* note */ A")]:
        write(root, "java/A.java", f"package {package}; public class A {{}}")
        source = f"import {imported}; class Main {{}}"
        write(root, "java/Main.java", source)
        args = dict(operation="dependencies", file="java/Main.java", scope="java")
        site, = call(args)["evidence"]["imports"]
        assert site.get("destination") == "java/A.java", site
        assert site["spelling"] == imported and site["range"] == span(source, imported)
        reverse = call(dict(args, file="java/A.java", direction="reverse"))
        assert reverse["evidence"]["imports"] == [site]

    write(root, "pkg/app.cs", "using L = /* alias */ P.Lib;")
    link, = call(dict(operation="dependencies", file="pkg/app.cs", scope="pkg/lib.cs"))["evidence"]["imports"]
    assert link["spelling"] == "P.Lib" and link["destination"] == "pkg/lib.cs"

    for base, file in [("flat", "sub.rs"), ("folder", "sub/mod.rs")]:
        write(root, base + "/lib.rs", "mod sub;\nmod util;\n")
        write(root, base + "/util.rs", "pub fn outer() {}\n")
        write(root, base + "/sub/util.rs", "pub fn inner() {}\n")
        write(root, base + "/sub/lib.rs", "pub fn unrelated() {}\n")
        write(root, base + "/" + file, "use crate::util::outer;\nuse super::util::outer as alias;\n"
              "use self::util::inner;\nmod util;\n")
        args = dict(operation="dependencies", scope=base, file=base + "/" + file, depth=1)
        links = call(args)["evidence"]["imports"]
        assert [link.get("destination") for link in links] == [base + "/util.rs"] * 2 + [base + "/sub/util.rs"] * 2
        reverse = call(dict(args, file=base + "/util.rs", direction="reverse"))["evidence"]["imports"]
        assert {link["source"] for link in reverse} == {base + "/lib.rs", args["file"]}
        narrowed = call(dict(args, scope=[args["file"], base + "/sub/util.rs"]))["evidence"]["imports"]
        assert narrowed[0]["resolution"] == "unresolved" and "destination" not in narrowed[0]

    main, = call(dict(operation="repository_map", scope="pkg/lib.cs"))["evidence"]["inventory"]["entryPoints"]
    assert main["qualifiedName"] == "P.Lib.Main" and main["inferred"]

    write(root, "mixed/lib.ts", "export type Foo = number;\nexport const Bar = 1;\n")
    write(root, "mixed/use.ts",
          'import {type Foo, Bar} from "./lib";\nimport {type Foo as A, type Foo as B} from "./lib";\n'
          'export {type Foo, Bar} from "./lib";\nimport type * as L from "./lib";\nexport * from "./lib";\n')
    sites = call(dict(operation="dependencies", file="mixed/use.ts", scope="mixed"))["evidence"]["imports"]
    assert [s["typeOnly"] for s in sites] == [False, True, False, True, False]
    assert all(s["destination"] == "mixed/lib.ts" and not s["sideEffect"] for s in sites)


def check_php_imports(root, call):
    file = "php-uses/client.php"
    provider = "php-uses/types.php"
    source = (r"<?php namespace Front; use Acme\Pkg\{Box as B, function build}; "
              r"use \Acme\Pkg\Extra as E; use Missing\Pkg\{Absent};")
    write(root, file, source)
    write(root, provider, r"<?php namespace Acme\Pkg; class Box {} class Extra {} function build() {}")
    args = dict(operation="dependencies", file=file, scope="php-uses")
    sites = call(args)["evidence"]["imports"]
    tokens = ["Box", "build", r"\Acme\Pkg\Extra", "Absent"]
    assert [s["spelling"] for s in sites] == tokens
    assert [s["range"] for s in sites] == [span(source, token) for token in tokens]
    assert [s.get("destination") for s in sites] == [provider] * 3 + [None], sites
    assert sites[-1]["resolution"] == "external"
    reverse = call(dict(args, direction="reverse", file=provider))["evidence"]
    assert reverse["imports"] == sites[:3]
    inventory = call(dict(operation="repository_map", scope="php-uses"))["evidence"]["inventory"]
    assert inventory["resolvedImportCount"] == 3
    assert inventory["frequentlyReferenced"] == [dict(path=provider, importers=1, example=sites[0])]
    source = (r"<?php use acme\PKG\BOX; use function Acme\pkg\BUILD; "
              r"use acme\pkg\{extra, const BOX}; use const Acme\Pkg\build;")
    write(root, file, source)
    sites = call(args)["evidence"]["imports"]
    assert [s.get("destination") for s in sites] == [provider] * 3 + [None, None], sites
    assert sites[0]["spelling"] == r"acme\PKG\BOX" and sites[1]["range"] == span(source, r"Acme\pkg\BUILD")
    inventory = call(dict(operation="repository_map", scope="php-uses"))["evidence"]["inventory"]
    assert inventory["resolvedImportCount"] == 3


def check_rust_parents(root, call):
    for names in (("lib.rs", "main.rs"), ("first.rs", "second.rs")):
        base = "shared-" + names[0][:-3]
        owners = [base + "/" + name for name in names]
        for path in owners:
            write(root, path, "mod shared; pub fn go() {}")
        child = base + "/shared.rs"
        write(root, child, "use super::go; use crate::go as other;")
        args = dict(operation="dependencies", file=child, scope=base)
        sites = call(args)["evidence"]["imports"]
        assert [s["resolution"] for s in sites] == ["ambiguous", "ambiguous"], sites
        for path in owners:
            assert not call(dict(args, file=path, direction="reverse"), "empty")["evidence"]["imports"]
            sites = call(dict(args, scope=[path, child]))["evidence"]["imports"]
            assert [s["destination"] for s in sites] == [path, path], sites
    entry, parent, child = "uses/lib.rs", "uses/a.rs", "uses/a/b.rs"
    write(root, entry, "pub mod a; pub fn root() {}")
    write(root, parent, "pub mod b; pub fn work() {}")
    paths = ["super::work", "super::super::root", "crate :: root", "crate::/*note*/a::work"]
    source = "\n".join(f"use {path} as item{i};" for i, path in enumerate(paths))
    write(root, child, source)
    args = dict(operation="dependencies", scope="uses", file=child)
    sites = call(args)["evidence"]["imports"]
    assert [site["spelling"] for site in sites] == paths
    assert [site["range"] for site in sites] == [span(source, path) for path in paths]
    assert [site["destination"] for site in sites] == [parent, entry, entry, parent]
    reverse = call(dict(args, file=entry, direction="reverse"))["evidence"]["imports"]
    assert reverse == sites[1:3]

    for base, module in [("nested-flat", "a.rs"), ("nested-dir", "a/mod.rs")]:
        entry = base + "/main.rs"
        caller = base + "/c.rs"
        child = base + "/a/b.rs"
        write(root, entry, "mod a; mod c;")
        write(root, base + "/" + module, "pub mod b; pub mod missing;")
        write(root, child, "pub fn f() {}")
        write(root, base + "/a/other.rs", "pub fn f() {}")
        write(root, caller, "use crate::a::b::f; use super::a::b as nested; use crate::a::missing; "
              "use crate::a::other::f; use crate::a::b::missing::f;")
        args = dict(operation="dependencies", scope=base, file=caller, depth=1)
        sites = call(args)["evidence"]["imports"]
        assert [s.get("destination") for s in sites] == [child, child, None, None, None], sites
        assert all(s["resolution"] == "unresolved" for s in sites[2:])
        for opts in [dict(destination=child), dict(file=child, direction="reverse", destination=caller)]:
            assert call(dict(args, **opts))["evidence"]["pathFound"]
        write(root, base + "/a/b/mod.rs", "pub fn f() {}")
        sites = call(args)["evidence"]["imports"]
        assert [s["resolution"] for s in sites[:2]] == ["ambiguous", "ambiguous"]

    for entry in ("app.rs", "lib.rs"):
        base = "crate-" + entry[:-3]
        write(root, base + "/" + entry, "mod sub; mod util;")
        write(root, base + "/util.rs", "pub fn root() {}")
        write(root, base + "/sub.rs", "mod nested; mod util; use crate::util::root; use super::util::root as other;")
        write(root, base + "/sub/util.rs", "pub fn child() {}")
        nested = base + "/sub/nested.rs"
        write(root, nested, "use super::util::child; use super::super::util::root; "
              "use crate::util::root as other; use super::super::super::util::missing;")
        target = base + "/util.rs"
        child = base + "/sub/util.rs"
        args = dict(operation="dependencies", scope=base, file=base + "/sub.rs")
        sites = call(args)["evidence"]["imports"]
        assert [s.get("destination") for s in sites] == [nested, child, target, target], sites
        sites = call(dict(args, file=nested))["evidence"]["imports"]
        assert [s.get("destination") for s in sites] == [child, target, target, None], sites
        assert sites[-1]["resolution"] == "unresolved"
        reverse = call(dict(args, file=target, direction="reverse"))["evidence"]
        assert [s["source"] for s in reverse["imports"]].count(nested) == 2
        narrowed = call(dict(args, file=nested, scope=[target, child]))["evidence"]["imports"]
        assert all(s["resolution"] == "unresolved" for s in narrowed)


def check_ranked_prefix(root, call):
    # Mix ties at the cutoff with a late high score. Repeated imports from
    # the same file contribute one vote but keep the first witness.
    paths = ["rank/" + name for name in ("Alpha", "apps", "b", "c", "z")]
    for directory in paths:
        write(root, directory + "/lib.js", "")
        write(root, directory + "/main.js", 'import "./lib.js";\nimport "./lib.js";\n')
    write(root, "rank/z/extra.js", 'import "./lib.js";\n')
    args = dict(operation="repository_map", scope="rank")
    full = call(dict(args, maxEntries=5))["evidence"]["inventory"]
    order = paths[-1:] + paths[:-1]
    assert [d["path"] for d in full["directories"]] == order
    assert [m["path"] for m in full["frequentlyReferenced"]] == [p + "/lib.js" for p in order]
    assert [m["importers"] for m in full["frequentlyReferenced"]] == [2, 1, 1, 1, 1]
    for count in (1, 3, 4):
        data = call(dict(args, maxEntries=count), "clipped")
        assert data["limitsReached"] == ["maxEntries"]
        actual = data["evidence"]["inventory"]
        assert actual == dict(full, directories=full["directories"][:count],
                              frequentlyReferenced=full["frequentlyReferenced"][:count])


def check_resolution(root, call):
    check_ranked_prefix(root, call)
    check_php_imports(root, call)
    check_rust_parents(root, call)
    write(root, "names/a.cs", "namespace Top { namespace Nested { class X {} } }")
    write(root, "names/b.cs", "using Nested; using Top.Nested; class B {}")
    for extra in (False, True):
        if extra:
            write(root, "names/c.cs", "namespace Nested { class Y {} }")
        args = dict(operation="dependencies", file="names/b.cs", scope="names")
        rows = call(args)["evidence"]["imports"]
        assert [r.get("destination", r["resolution"]) for r in rows] == [
            "names/c.cs" if extra else "external", "names/a.cs"], rows
    write(root, "provider.py", "def fetch(): pass\n")
    args = dict(operation="dependencies", file="nested/client.py", scope="provider.py", destination="provider.py")
    for origin in ("...provider import fetch", "... import provider", "....provider import fetch as get"):
        source = f"from {origin}\n"
        write(root, "nested/client.py", source)
        graph = call(args)["evidence"]
        site, = graph["imports"]
        assert site["resolution"] == "unresolved" and "destination" not in site, site
        assert not graph["pathFound"] and not graph["edgePath"] and len(graph["modules"]) == 1
        assert site["range"] == span(source, origin.split()[0])
    for origin in ("..provider import fetch", ".. import provider"):
        write(root, "nested/client.py", f"from {origin}\n")
        assert call(args)["evidence"]["pathFound"]

    # Include tempting local names for external imports and multiple providers
    # for ambiguous ones. Only resolved sites may introduce a new module.
    cases = [
        ("app.js", 'import "./lib.js"; import "./lib"; import "lib"; export {run} from "./lib.tsx";',
         {"lib.js": "", "lib.tsx": ""},
         [('"./lib.js"', "lib.js"), ('"./lib"', "ambiguous"), ('"lib"', "external"), ('"./lib.tsx"', "lib.tsx")]),
        ("app.tsx", 'import {run} from "./lib"; export {run} from "./lib.js";',
         {"lib.js": "", "lib.tsx": ""}, [('"./lib"', "ambiguous"), ('"./lib.js"', "lib.js")]),
        ("app.go", 'package demo\nimport _ "cases/lib"\n',
         {"lib/a.go": "package lib\n", "lib/b.go": "package lib\n"}, [('"cases/lib"', "ambiguous")]),
        ("app.rs", "mod lib;\nmod inline { }\nuse self::lib::f;\n",
         {"lib.rs": "", "lib/mod.rs": ""}, [("lib", "ambiguous"), ("self::lib::f", "ambiguous")]),
        ("app.php", r"<?php use Lib\{Box as B, Thing};",
         {"Box.php": "<?php namespace Lib; class Box {}", "Thing.php": "<?php namespace Lib; class Thing {}"},
         [("Box", "Box.php"), ("Thing", "Thing.php")]),
        ("app.cpp", '#include "lib.h"\n#include <lib.h>\n#include HEADER\n#include "/lib.h"\n', {"lib.h": ""},
         [('"lib.h"', "lib.h"), ("<lib.h>", "external"), ("HEADER", "unresolved"), ('"/lib.h"', "unresolved")]),
        ("app.swift", "import Lib\n", {"Lib.swift": "struct Lib {}"}, [("Lib", "external")]),
        ("app.rb", "require_relative 'lib.rb'\nrequire 'lib'\nrequire_relative '/lib.rb'\n", {"lib.rb": ""},
         [("'lib.rb'", "lib.rb"), ("'lib'", "external"), ("'/lib.rb'", "unresolved")]),
        ("app.zig", 'const lib = @import("lib.zig");\nconst std = @import("std");\nconst other = @import("/lib.zig");\n',
         {"lib.zig": "", "std.zig": ""}, [('"lib.zig"', "lib.zig"), ('"std"', "external"), ('"/lib.zig"', "unresolved")]),
    ]
    for name, source, providers, expected in cases:
        file = "cases/" + name
        write(root, file, source)
        scope = [file]
        for path, body in providers.items():
            scope.append("cases/" + path)
            write(root, scope[-1], body)
        data = call(dict(operation="dependencies", file=file, scope=scope))["evidence"]
        modules = [file]
        for site, (spelling, target) in zip(data["imports"], expected, strict=True):
            assert site["source"] == file and site["spelling"] == spelling, site
            assert site["range"] == span(source, spelling), site
            if target in providers:
                assert site["resolution"] == "resolved" and site["destination"] == "cases/" + target, site
                modules.append("cases/" + target)
            else:
                assert site["resolution"] == target and "destination" not in site, site
        assert [m["path"] for m in data["modules"]] == modules, (file, data)

    # Self imports are resolved sites, but do not create another importer.
    write(root, "self.py", "import self\nimport self\n")
    inventory = call(dict(operation="repository_map", scope="self.py"))["evidence"]["inventory"]
    assert inventory["importCount"] == inventory["resolvedImportCount"] == 2
    assert inventory["referencedModuleCount"] == 0 and inventory["frequentlyReferenced"] == []


def check_limits(root, call):
    args = dict(operation="dependencies", scope="small", file="small/demo.py")
    survey = dict(operation="repository_map", scope="small")
    for bad in (dict(args, destination="../x.py"), dict(args, target="f"), dict(args, language="cpp"),
                dict(args, file="notes.txt"), dict(args, depth=0), dict(args, direction="up"),
                dict(operation="dependencies", file="x.py"), dict(operation="dependencies", scope="."),
                dict(survey, file="x.py"), dict(survey, depth=1), dict(survey, maxNodes=1),
                dict(survey, destination="x.py"), dict(survey, direction="reverse"), dict(operation="repository_map")):
        call(dict(bad, dryRun=True), "invalid")
        call(bad, "invalid")
    for request in (args, survey):
        unknown = dict(request, language="unknown")
        assert call(unknown, "unsupported") == call(dict(unknown, dryRun=True), "unsupported")
    write(root, "small/demo.py", 's = "import x"\n# import y\ndef f(): pass\n')
    call(args, "empty")
    assert call(survey)["evidence"]["inventory"]["importCount"] == 0
    write(root, "small/demo.py", 'def bad(:\n')
    assert call(survey, "partial")["hasSyntaxErrors"]
    write(root, "small/demo.py", b"\x00")
    assert call(survey, "partial")["scanned"]["treeBuilds"] == 0
    write(root, "small/demo.py", "x = " + "(" * 300 + "1" + ")" * 300 + "\nimport os\n")
    partial = call(args, "partial")
    assert partial["limitsReached"] == ["analysis"] and not partial["hasSyntaxErrors"]
    assert partial["diagnostics"] == [dict(path=args["file"], message="Import traversal depth limit reached")]
    assert [site["spelling"] for site in partial["evidence"]["imports"]] == ["os"]
    write(root, "small/demo.py", "import " + "x"*4097 + "\n")
    assert call(args, "partial")["limitsReached"] == ["analysis"]
    write(root, "small/demo.py", ("import " + "x"*2000 + "\n")*100)
    assert call(args, "clipped")["limitsReached"] == ["evidenceBytes"]
    write(root, "small/demo.py", ("import " + "x"*2000 + "\n")*1200)
    assert call(survey, "partial")["limitsReached"] == ["analysis"]

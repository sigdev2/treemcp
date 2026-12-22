"""Check Tree-sitter query results against explicit expectations through MCP stdio."""

from collections import Counter
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from check_workspace import checked_project, session, span, wire_session, write


def hit(*captures, pattern=0):
    return pattern, captures


PYTHON_SOURCE = """\
from api import get, post
from api import get, delete
from api import delete, post

@trace
async def fetch(client, key):
    return await client.get(key, timeout=5)

@trace
async def typed(client, key) -> bytes:
    return await client.post(key, timeout=10)

@trace
def sync(client, key):
    return client.get(key, timeout=20)

async def other(client, key):
    await cache.get(key, timeout=30)
    await client.put(key, timeout=40)
    await client.get(key, retries=50)

names = [item.name for item in records if item.ready]
all_names = [item.name for item in records]
stream = (item.name for item in records if item.ready)
"""

PYTHON_QUERIES = [
    ("approved-imports", """
        ((import_from_statement module_name: (dotted_name) @module
           . name: (dotted_name) @member . name: (dotted_name) @member .)
          (#any-of? @member "get" "post"))
     """, [hit(("module", "api"), ("member", "get"), ("member", "post"))]),
    ("unannotated-async", """
        (decorated_definition
          (decorator (identifier) @decorator)
          definition: (function_definition "async" name: (identifier) @fn !return_type))
     """, [hit(("decorator", "trace"), ("fn", "fetch"))]),
    ("awaited-timeouts", """
        ((await (call
          function: (attribute object: (identifier) @receiver attribute: (identifier) @method)
          arguments: (argument_list (keyword_argument name: (identifier) @key value: (_) @value))))
          (#eq? @receiver "client")
          (#any-of? @method "get" "post")
          (#eq? @key "timeout"))
     """, [hit(("receiver", "client"), ("method", "get"), ("key", "timeout"), ("value", "5")),
           hit(("receiver", "client"), ("method", "post"), ("key", "timeout"), ("value", "10"))]),
    ("no-captures", "(decorator)", [hit(), hit(), hit()]),
    ("filtered-comprehension", """
        (list_comprehension
          body: (attribute attribute: (identifier) @field)
          (for_in_clause left: (identifier) @target right: (_) @collection)
          (if_clause (_) @condition))
     """, [hit(("field", "name"), ("target", "item"), ("collection", "records"), ("condition", "item.ready"))]),
]


CPP_SOURCE = """\
#include <vector>
#include "service.hpp"
int transform(int);
int transform(int x) { return x; }
void run() {
    io::read<int>(src);
    io::read(src);
    read<int>(src);
    client.read(1);
    client->read(2);
    client.write(3);
    client.read(4, 5);
    client.read(flag);
    read(6);
}
"""

CPP_QUERIES = [
    ("local-include", "(preproc_include path: (string_literal (string_content) @header))",
     [hit(("header", "service.hpp"))]),
    ("functions", """
        (declaration declarator: (function_declarator declarator: (identifier) @decl))
        (function_definition declarator: (function_declarator declarator: (identifier) @def))
     """, [hit(("decl", "transform")), hit(("def", "transform"), pattern=1), hit(("def", "run"), pattern=1)]),
    ("qualified-template", """
        (call_expression function: (qualified_identifier
          scope: (namespace_identifier) @ns
          name: (template_function name: (identifier) @fn
            arguments: (template_argument_list (type_descriptor) @type))))
     """, [hit(("ns", "io"), ("fn", "read"), ("type", "int"))]),
    ("member-call", """
        ((call_expression function: (field_expression
          argument: (identifier) @object operator: "." field: (field_identifier) @method)
          arguments: (argument_list . [(number_literal) (identifier)] @arg .))
          (#not-eq? @method "write"))
     """, [hit(("object", "client"), ("method", "read"), ("arg", "1")),
           hit(("object", "client"), ("method", "read"), ("arg", "flag"))]),
]


PAIR_SOURCE = """\
same(a, b) == pair(a, b)
swapped(a, b) == pair(b, a)
mixed(a, b) == pair(a, c)
short_equal(a) == pair(a, b)
long_equal(a, b) == pair(a)
short_different(x) == pair(a, b)
long_different(x, y) == pair(a)
"""

PAIR_PATTERN = """
    (comparison_operator
      (call function: (identifier) @case
            arguments: (argument_list . (identifier) @lhs . (identifier)? @lhs .))
      (call arguments: (argument_list . (identifier) @rhs . (identifier)? @rhs .)))
"""

PAIR_QUERIES = [
    ("pairwise-equal", f"({PAIR_PATTERN} (#eq? @lhs @rhs))",
     [hit(("case", "same"), ("lhs", "a"), ("lhs", "b"), ("rhs", "a"), ("rhs", "b"))]),
    ("pairwise-different", f"({PAIR_PATTERN} (#not-eq? @lhs @rhs))",
     [hit(("case", "swapped"), ("lhs", "a"), ("lhs", "b"), ("rhs", "b"), ("rhs", "a"))]),
]


def check_matches(result, expected, source, path, syntax_errors):
    assert "isError" not in result, result
    assert result["hasSyntaxErrors"] == syntax_errors, result
    assert not result["incomplete"] and not result["truncated"], result
    raw = source.encode("utf-8")
    actual = []
    for match in result["matches"]:
        assert match.get("path") == path and not match["capturesTruncated"], match
        captures = []
        for capture in match["captures"]:
            span = capture["range"]
            start, end = span["startByte"], span["endByte"]
            assert 0 <= start <= end <= len(raw), span
            assert not capture["textTruncated"] and raw[start:end].decode("utf-8") == capture["text"], capture
            for key, offset in [("start", start), ("end", end)]:
                assert span[key + "Row"] == raw.count(b"\n", 0, offset), span
                assert span[key + "Column"] == offset - raw.rfind(b"\n", 0, offset) - 1, span
            captures.append((capture["name"], capture["text"]))
        actual.append(hit(*captures, pattern=match["patternIndex"]))
    # Cursor order and batch sort order can differ. Capture order and multiplicity matter.
    assert Counter(actual) == Counter(expected), (actual, expected)


def check_cursor_traversal(call, root):
    # A selective query must descend through non-matching ancestors. At the
    # arguments, a live sibling pattern spans a subtree with no pattern start.
    expression = "send(314159, [None, True, False], café)"
    source = "result = " + "(" * 48 + expression + ")" * 48 + "\r\n"
    number = ("n", "314159")
    check_group(call, root, "nested/service.py", "python", source, [
        ("deep-leaf", "(integer) @n", [hit(number)]),
        ("skip-siblings", "((integer) @n (identifier) @last)", [hit(number, ("last", "café"))]),
        ("adjacent-only", "((integer) @n . (identifier) @last)", []),
        ("wildcard-root", '((_) @n (#eq? @n "314159"))', [hit(number)]),
        ("anonymous", '"," @comma', [hit(("comma", ","))] * 4),
    ])


def check_tree(call, root):
    # The missing semicolon is an anonymous, zero-width child after the identifier.
    source = "int x"
    path = "declaration.txt"
    write(root, path, source)
    expected = [("translation_unit", 0, True, False, 0, 5), ("declaration", 1, True, False, 0, 5),
                ("primitive_type", 2, True, False, 0, 3), ("identifier", 2, True, False, 4, 5),
                (";", 2, False, True, 5, 5)]
    for selector in [dict(source=source), dict(path=path)]:
        tree = call("syntax_tree", language="cpp", maxDepth=2, maxNodes=5, **selector)
        assert tree["hasSyntaxErrors"] and not tree["truncated"], tree
        assert len(tree["nodes"]) == len(expected), tree
        for node, (kind, depth, named, missing, start, end) in zip(tree["nodes"], expected):
            assert node == dict(type=kind, depth=depth, named=named, missing=missing,
                                range=dict(startByte=start, endByte=end, startRow=0, endRow=0,
                                           startColumn=start, endColumn=end)), node


def check_query_diagnostics(call):
    child = " (expression_statement (assignment left: (identifier)))"
    wide = "(module" + child * 130 + ")"
    assert call("query_validate", query=wide) == dict(valid=True, patternCount=1)
    # The outer assignment, its field prefixes and the identifier share one stack.
    nested = "(assignment " + "left: " * 126
    assert call("query_validate", query=nested + "(identifier))")["valid"]
    prefix = "; π\n" + nested + "left: "
    escaped = r'((identifier) @x (#eq? @x "a\"b") '
    cases = [("(identifier", 11, "Invalid query syntax"),
             (prefix + "(identifier))", len(prefix.encode()), "Query nesting and field prefix limit exceeded"),
             ("(identifier (identifier))", 12, "Invalid pattern structure"),
             ('((identifier) @x (#eq? @unset "v"))', 24, "Unknown capture"),
             ("; comment only", 0, "Expected a query pattern"),
             (escaped + "(#wrong? @x))", len(escaped) + 1, "Unsupported predicate or directive: wrong?")]
    for query, offset, message in cases:
        result = call("query_validate", query=query)
        assert result == dict(valid=False, diagnostic=dict(byteOffset=offset, message=message)), result


ROOT_TYPES = {
    "python": "module", "c": "translation_unit", "cpp": "translation_unit",
    "rust": "source_file", "go": "source_file", "java": "program",
    "javascript": "program", "typescript": "program", "tsx": "program",
    "ruby": "program", "swift": "source_file", "kotlin": "source_file", "php": "program",
    "haskell": "haskell", "zig": "source_file", "csharp": "compilation_unit",
}


def check_group(call, root, path, language, source, cases, syntax_errors=False):
    write(root, path, source)
    for selector in (dict(source=source), dict(path=path)):
        tree = call("syntax_tree", language=language, maxDepth=0, **selector)
        node, = tree["nodes"]
        assert tree["truncated"] and tree["hasSyntaxErrors"] == syntax_errors, (path, tree)
        assert node == dict(type=ROOT_TYPES[language], depth=0, named=True, missing=False,
                            range=span(source, source)), (path, node)
    scope = [Path(path).parent.as_posix()]
    queries = [dict(id=name, language=language, query=query) for name, query, _ in cases]
    batch = call("batch_search", paths=scope, queries=queries)
    assert not batch["incomplete"] and not batch["truncated"] and not batch["deadlineExceeded"], batch
    assert [item["id"] for item in batch["items"]] == [q["id"] for q in queries]
    for item, (name, query, expected) in zip(batch["items"], cases):
        for mode, args in [("source", dict(source=source)), ("path", dict(path=path)), ("paths", dict(paths=scope)),
                           ("batch", None)]:
            try:
                result = item if mode == "batch" else call(language=language, query=query, **args)
                check_matches(result, expected, source, None if mode == "source" else path, syntax_errors)
            except (AssertionError, KeyError) as error:
                raise AssertionError(f"{path}, {name}, {mode}: {error}") from error


LANGUAGE_QUERIES = [
    ("c", "sample.c", "int f(void) { return _Generic(1, int: 2); }", "(generic_expression) @node",
     "_Generic(1, int: 2)"),
    ("rust", "sample.rs", "fn run() {}", "(function_item name: (identifier) @node)", "run"),
    ("javascript", "sample.jsx", "export const ui = <Box/>;", "(jsx_self_closing_element) @node", "<Box/>"),
    ("typescript", "sample.ts", "interface Box {}", "(interface_declaration name: (type_identifier) @node)", "Box"),
    ("tsx", "sample.tsx", "const ui: JSX.Element = <Box/>;", "(jsx_self_closing_element) @node", "<Box/>"),
    ("go", "sample.go", "package main\nfunc Run() {}\n", "(function_declaration name: (identifier) @node)", "Run"),
    ("java", "Sample.java", "class Box {}", "(class_declaration name: (identifier) @node)", "Box"),
    ("ruby", "sample.rb", "def ready?; true; end", "(method name: (identifier) @node)", "ready?"),
    ("kotlin", "sample.kt", "object Box {}", "(object_declaration name: (identifier) @node)", "Box"),
    ("swift", "sample.swift", "struct Box {}", "(class_declaration name: (type_identifier) @node)", "Box"),
    ("php", "sample.php", "<b><?php trait Box {}", "(trait_declaration name: (name) @node)", "Box"),
    ("haskell", "sample.hs", "run x = x", "(function name: (variable) @node)", "run"),
    ("zig", "sample.zig", 'test "api" {}', "(test_declaration (string) @node)", '"api"'),
    ("csharp", "sample.cs", "record Box(int X);", "(record_declaration name: (identifier) @node)", "Box"),
]


def check_parser_reuse(executable):
    cases = [("python", "def f(x):\n    return x\n"), ("cpp", "template<class T> struct Box {};")]
    cases.extend((language, source) for language, _, source, _, _ in LANGUAGE_QUERIES)
    # Force the same worker through grammar changes and error recovery. Compare
    # the full tree, including missing nodes and byte ranges, with a new process.
    with tempfile.TemporaryDirectory() as temp, session(executable, Path(temp), "--workers", "1") as warm:
        for language, source in cases:
            args = dict(language=language, source=source)
            with session(executable, Path(temp), "--workers", "1") as fresh:
                expected = fresh("syntax_tree", **args)
            assert expected["nodes"] and not expected["hasSyntaxErrors"], language
            assert warm("syntax_tree", **args) == expected, language
            warm("syntax_tree", language=language, source="({\n")
            assert warm("syntax_tree", **args) == expected, language


def check_languages(call, root):
    for language, file, source, query, expected in LANGUAGE_QUERIES:
        assert call("query_validate", language=language, query=query)["valid"]
        assert call("query_validate", language=language, query=query, explain=True)["explanation"]["captureCount"] == 1
        check_group(call, root, "languages/" + file, language, source,
                    [("capture", query, [hit(("node", expected))])])

    header = "headers/shared.h"
    write(root, header, "typedef int Value;")
    queries = [dict(id=lang, language=lang, query="(type_definition declarator: (type_identifier) @name)")
               for lang in ("c", "cpp")]
    result = call("batch_search", queries=queries, paths=["headers", header])
    assert result["stats"] == dict(filesVisited=1, filesRead=1, filesParsed=1, treeBuilds=2, queryExecutions=2), result
    assert [item["id"] for item in result["items"]] == ["c", "cpp"]
    for item, query in zip(result["items"], queries):
        check_matches(item, [hit(("name", "Value"))], "typedef int Value;", header, False)
        assert item["matches"] == call(
            language=query["language"], query=query["query"], paths=["headers"])["matches"]
    write(root, header, "template<class T> struct Value {};")
    assert call("syntax_tree", path=header, language="c")["hasSyntaxErrors"]
    assert not call("syntax_tree", path=header, language="cpp")["hasSyntaxErrors"]


def check_skill_examples(executable):
    repo = Path(__file__).resolve().parents[1]
    root = repo / "tests/fixtures/opencode"
    guides = repo / "integrations/opencode-v2/.opencode/skills/structural-search/references"
    workflows = (guides / "workflows.md").read_text(encoding="utf-8")
    cli = (guides / "cli-call.md").read_text(encoding="utf-8")
    examples = [json.loads(block) for block in re.findall(r"^```json\n(.*?)\n```$", workflows, re.M | re.S)]
    commands = re.findall(r"call (\w+) --args - <<'JSON'\n(.*?)\nJSON$", cli + "\n" + workflows, re.M | re.S)
    with wire_session(executable, root.parent, "--workspace-mode", "multi-project") as (_, _, request):
        workspace_id = checked_project(request, root)

        def example(name):
            params = examples.pop(0)
            tool, stdin = commands.pop(0)
            assert tool == params["name"] == name, (tool, params)
            args = params["arguments"]
            expected = json.loads(stdin)
            if name == "symbol_search":
                assert args == dict(expected, projectRoot="<root>"), params
                args["projectRoot"] = str(root)
            elif "path" in expected or "paths" in expected:
                assert args == dict(expected, workspaceId="<id>"), params
                args["workspaceId"] = workspace_id
            else:
                assert args == expected, params
            reply = request("tools/call", params)
            assert not reply.get("isError"), reply
            run = subprocess.run([executable, "--workspace-root", root, "call", tool, "--args", "-"],
                                 input=stdin.encode(), cwd=root.parent, capture_output=True, timeout=10, check=True)
            assert not run.stderr and json.loads(run.stdout) == reply["structuredContent"], (run, reply)
            return args, reply["structuredContent"]

        single, result = example("structural_search")
        match, = result["matches"]
        capture, = match["captures"]
        assert (match["path"], capture["text"], capture["range"]["startRow"]) == ("src/worker.py", "refresh", 1)
        _, tree = example("syntax_tree")
        named = [n["type"] for n in tree["nodes"] if n["named"]]
        assert named[:3] == ["module", "function_definition", "identifier"], tree
        validation, result = example("query_validate")
        assert validation["query"] == single["query"] and result["valid"], result
        qt, result = example("structural_search")
        match, = result["matches"]
        assert [c["text"] for c in match["captures"]] == ["QObject", "connect"], match
        assert match["path"] == qt["path"] and match["captures"][0]["range"]["startRow"] == 1, match
        python_batch, batch = example("batch_search")
        assert not batch["incomplete"] and not batch["truncated"] and batch["stats"]["treeBuilds"] == 2, batch
        actual = {item["id"]: sorted((match["path"], capture["range"]["startRow"], capture["text"])
                                     for match in item["matches"] for capture in match["captures"])
                  for item in batch["items"]}
        assert actual == {"functions": [("src/task.py", 0, "dispatch"), ("src/worker.py", 1, "refresh")],
                          "classes": [("src/worker.py", 0, "Worker")]}, actual
        python_batch["queries"][1]["query"] = "(missing_node)"
        python_batch["maxTotalMatches"] = 1
        partial = request("tools/call", {"name": "batch_search", "arguments": python_batch})["structuredContent"]
        functions, classes = partial["items"]
        assert partial["truncated"] and partial["incomplete"], partial
        assert functions["truncated"] and len(functions["matches"]) == 1, functions
        assert classes["incomplete"] and classes["error"]["byteOffset"] == 1 and not classes["matches"], classes

        module, api = example("symbol_search")
        assert module["file"] == "src/task.py" and api["status"] == "complete", api
        entry, = api["evidence"]["entries"]
        assert entry["parent"] is None and entry["range"]["startRow"] == 0, entry
        assert entry["signature"] == "def dispatch():" and not entry["signatureTruncated"], entry

        source, outline = example("symbol_search")
        assert [e["signature"] for e in outline["evidence"]["entries"]] == ["class Cache", "static int size()", "static void clear()"]
        method = outline["evidence"]["entries"][2]
        assert method["range"]["startRow"] == 7 and method["range"]["startByte"] == 79, method
        incoming, graph = example("symbol_search")
        assert incoming == dict(source, target=method["qualifiedName"], startByte=method["range"]["startByte"],
                                operation="callers", depth=1, scope=["navigation"], maxFiles=2), incoming
        assert graph["status"] == "partial" and not graph["evidence"]["ambiguous"], graph
        assert graph["scanned"]["files"] == ["navigation/cache.h", "navigation/jobs.cpp"], graph
        assert graph["diagnostics"][0]["path"] == "navigation/start.cpp", graph
        assert [n["qualifiedName"] for n in graph["evidence"]["nodes"]] == ["Cache::clear", "reset"], graph
        edge, = graph["evidence"]["edges"]
        assert (edge["caller"], edge["callee"], edge["range"]["startRow"]) == (1, 0, 4), edge
        site, = graph["evidence"]["unresolved"]
        assert (site["spelling"], site["reason"], site["range"]["startRow"]) == ("other.clear", "dynamic", 10), site

        limited, scan = example("symbol_search")
        assert limited == dict(source, target="Cache::clear", operation="callers", depth=1,
                               scope=["navigation"], maxFiles=1), limited
        assert scan["scanned"]["files"] == ["navigation/cache.h"] and scan["evidence"]["nodes"] == graph["evidence"]["nodes"][:1], scan
        assert scan["status"] == "partial" and not scan["evidence"]["edges"], scan

        direct_args, direct = example("symbol_search")
        chain_args, chain = example("symbol_search")
        assert direct_args == dict(chain_args, depth=1), direct_args
        assert direct["plan"]["depth"] == 1 and direct["status"] == "complete", direct
        assert direct["evidence"]["nodes"] == chain["evidence"]["nodes"][:2] and direct["evidence"]["edges"] == chain["evidence"]["edges"][:1], direct
        assert direct["evidence"]["nodes"][0]["range"]["startRow"] == 2, direct
        assert chain["plan"]["operation"] == "callees" and chain["plan"]["depth"] == 2, chain
        assert chain["status"] == "complete", chain
        assert [n["qualifiedName"] for n in chain["evidence"]["nodes"]] == ["main", "reset", "Cache::clear"], chain
        assert [(e["caller"], e["callee"], e["range"]["startRow"]) for e in chain["evidence"]["edges"]] == [
            (0, 1, 4), (1, 2, 4)], chain
        _, inventory = example("symbol_search")
        hit, = inventory["evidence"]["items"][0]["matches"]
        assert hit["qualifiedName"] == "Worker.refresh"
        position, lookup = example("symbol_search")
        assert (position["file"], position["row"], position["column"]) == (
            hit["path"], hit["range"]["startRow"], hit["range"]["startColumn"])
        node = lookup["evidence"]["node"]
        assert node["range"] == hit["range"] and node["field"] == "name" and node["text"] == "refresh"
        assert lookup["evidence"]["ancestors"][0]["type"] == "function_definition"
        _, imports = example("symbol_search")
        item, = imports["evidence"]["items"]
        assert item["kind"] == "import" and item["status"] == "complete"
        header, = item["matches"]
        assert (header["path"], header["name"], header["range"]["startRow"]) == ("navigation/jobs.cpp", '"cache.h"', 0)
        _, counts = example("symbol_search")
        assert counts["status"] == "partial" and not counts["clipped"] and not counts["absenceSupported"]
        assert counts["scanned"]["files"] == ["src/task.py"] and counts["limitsReached"] == ["maxFiles"]
        assert counts["evidence"]["totals"]["codeLines"] == 2
        _, names = example("symbol_search")
        assert names["status"] == "clipped" and names["clipped"] and not names["absenceSupported"]
        assert names["limitsReached"] == ["maxMatches"] and names["scanned"]["filesRead"] == 2
        functions, = names["evidence"]["items"]
        match, = functions["matches"]
        assert not functions["absenceSupported"] and functions["status"] == "clipped"
        assert (match["path"], match["name"], match["range"]["startRow"]) == ("src/task.py", "dispatch", 0)
        _, related = example("symbol_search")
        assert related["unresolvedDispatch"] and not related["evidence"]["tests"]
        _, change = example("symbol_search")
        review = change["evidence"]
        assert review["changes"] == [dict(status="mapped", node=0)]
        assert [route["edgePath"] for route in review["impact"]] == [[], [0], [1, 0]]
        assert review["affectedFiles"] == ["navigation/cache.h", "navigation/jobs.cpp", "navigation/start.cpp"]
        _, single = example("symbol_search")
        _, grouped = example("symbol_search")
        worker, task = grouped["evidence"]["results"]
        assert worker["source"] == single["evidence"]["source"]
        assert worker["source"]["text"].splitlines() == ["def refresh(self):", "        pass"]
        assert task["source"]["text"].splitlines() == ["def dispatch():", "    pass"]
        _, undocumented = example("symbol_search")
        hit, = undocumented["evidence"]["items"][0]["matches"]
        assert hit["qualifiedName"] == "Worker.refresh" and hit["documentation"] == {"status": "missing"}
        _, refs = example("symbol_search")
        ref, = refs["evidence"]["references"]
        assert ref["role"] == "definition" and ref["range"] == hit["range"]
        _, metrics = example("symbol_search")
        fn, = metrics["evidence"]["functions"]
        assert fn["breakdown"] == dict(base=1, decisions={}) and fn["complexity"] == 1
        _, survey = example("symbol_search")
        inventory = survey["evidence"]["inventory"]
        assert inventory["files"] == 3 and inventory["entryPoints"][0]["range"]["startRow"] == 2
        _, route = example("symbol_search")
        site, = route["evidence"]["imports"]
        assert site["range"]["startRow"] == 0 and site["destination"] == "navigation/cache.h"
        assert route["evidence"]["edgePath"] == [0]
        assert not examples and not commands, (examples, commands)

        # Every inline MCP search must work as written after expanding placeholders.
        skill = (guides.parent / "SKILL.md").read_text(encoding="utf-8")
        skill += "\n" + (guides / "requests.md").read_text(encoding="utf-8")
        operations = set()
        cli_operations = set()
        payloads = []
        for match in re.finditer(r"`(\{.*?\})`", skill):
            args = json.loads(match[1])
            if "operation" not in args:
                payloads.append(args)
                continue
            assert args["projectRoot"] == "<root>", args
            preview = dict(args, projectRoot=str(root), dryRun=True)
            result = request("tools/call", dict(name="symbol_search", arguments=preview))["structuredContent"]
            assert result["status"] == "planned" and result["plan"]["operation"] == args["operation"], result
            operations.add(args["operation"])
            # Inline pairs use synthetic file names. Compare the two normalized
            # plans without opening files. The single-kind examples run below.
            command = re.match(r'\n`("<exe>" .+?)`', skill[match.end():])
            if command:
                words = shlex.split(command[1])
                assert words[:4] == ["<exe>", "--workspace-root", "<root>", "search"]
                output = subprocess.check_output([executable, "--workspace-root", root, *words[3:], "--dry-run"],
                                                 timeout=10)
                assert json.loads(output) == result, (args, words)
                cli_operations.add(words[4])
        assert operations == {"definitions", "references", "node_at", "outline", "source", "metrics", "callers", "callees", "tests", "dependencies", "repository_map"}
        assert cli_operations == operations

        custom = {}
        for command in re.findall(r'`("<exe>" --workspace-root "<root>" call .+?)`', skill):
            words = shlex.split(command)
            tool, flag, payload = words[4:]
            assert flag == "--args"
            args = json.loads(payload)
            if "paths" in args:
                args["workspaceId"] = workspace_id
            if tool == "query_validate":
                assert args in payloads
            if tool == "batch_search":
                assert dict(args, workspaceId="<id>") in payloads
            data = request("tools/call", dict(name=tool, arguments=args))["structuredContent"]
            output = subprocess.check_output([executable, "--workspace-root", root, *words[3:]], timeout=10)
            assert json.loads(output) == data, words
            custom[tool] = data
        assert custom["query_validate"]["valid"] and custom["syntax_tree"]["nodes"][0]["type"] == "module"
        params, statements = custom["batch_search"]["items"]
        # Single searches follow filesystem discovery order. The batch sorts by path.
        single_matches = sorted(custom["structural_search"]["matches"], key=lambda hit: hit["path"])
        assert params["matches"] == single_matches, (params["matches"], single_matches)
        assert [[hit["captures"][0]["text"] for hit in row["matches"]] for row in (params, statements)] == [
            ["()", "(self)"], ["pass", "pass"]]

        # Check the combined inventory and the two explicit single-kind examples.
        section = skill.split("### Python classes and functions together\n", 1)[1].split("\n## ", 1)[0]
        single, payload = re.findall(r"`(\{.*?\})`", section)
        classes, functions, command = re.findall(r'`("<exe>" .+?)`', section)
        args = json.loads(payload)
        assert args == dict(projectRoot="<root>", operation="definitions", language="python", scope="src")
        words = shlex.split(command)
        assert words[:3] == ["<exe>", "--workspace-root", "<root>"] and "--kind" not in words
        reply = request("tools/call", dict(name="symbol_search", arguments=dict(args, projectRoot=str(root))))
        result = reply["structuredContent"]
        cli_result = subprocess.check_output([executable, "--workspace-root", root, *words[3:]], timeout=10)
        assert result == json.loads(cli_result) and result["status"] == "complete"
        assert [(item["kind"], [hit["name"] for hit in item["matches"]])
                for item in result["evidence"]["items"]] == [("class", ["Worker"]), ("function", ["dispatch", "refresh"])]
        assert json.loads(single) == dict(args, kinds="class")
        with wire_session(executable, root, "--max-batch-queries", "1") as (_, _, limited):
            for cmd, item in zip((classes, functions), result["evidence"]["items"], strict=True):
                words = shlex.split(cmd)
                assert words[:5] == ["<exe>", "--workspace-root", "<root>", "--max-batch-queries", "1"]
                one = dict(json.loads(single), kinds=item["kind"], projectRoot=str(root))
                reply = limited("tools/call", dict(name="symbol_search", arguments=one))
                output = subprocess.check_output([executable, "--workspace-root", root, *words[3:]], timeout=10)
                data = reply["structuredContent"]
                assert data == json.loads(output) and data["evidence"]["items"] == [item], data


if __name__ == "__main__":
    executable = str(Path(sys.argv[1]).resolve())
    check_parser_reuse(executable)
    check_skill_examples(executable)
    with tempfile.TemporaryDirectory() as temp, session(executable, Path(temp)) as call:
        root = Path(temp)
        check_languages(call, root)
        check_cursor_traversal(call, root)
        check_tree(call, root)
        check_query_diagnostics(call)
        fields = "!alias !alternative !argument !arguments !attribute !cause !condition !consequence"
        check_group(call, root, "parents/demo.py", "python", "def hello():\n    x = y\n    return f(z)\n", [
            ("expression-parent", "(expression (identifier) @id) @parent",
             [hit(("parent", "f(z)"), ("id", "f"))]),
            ("parent-without-left", "(_ !left (identifier) @id) @parent",
             [hit(("parent", "def hello():\n    x = y\n    return f(z)"), ("id", "hello")),
              hit(("parent", "f(z)"), ("id", "f")), hit(("parent", "(z)"), ("id", "z"))]),
            ("eight-fields", f"(function_definition {fields} name: (identifier) @id)", [hit(("id", "hello"))]),
            ("ninth-field", f"(function_definition {fields} !name) @fn", []),
        ])
        for keyword in ("M", "MISS", "MISSIN"):
            validation = call("query_validate", query=f"({keyword})")
            assert not validation["valid"] and validation["diagnostic"]["byteOffset"] == 1, validation
        assert call("query_validate", query="(MISSING)")["valid"]
        check_group(call, root, "missing/declaration.cpp", "cpp", "int x",
                    [("missing-semicolon", "(MISSING) @token", [hit(("token", ""))])], syntax_errors=True)
        check_group(call, root, "python/service.py", "python", PYTHON_SOURCE, PYTHON_QUERIES)
        check_group(call, root, "cpp/service.cpp", "cpp", CPP_SOURCE, CPP_QUERIES)
        check_group(call, root, "pairs/compare.py", "python", PAIR_SOURCE, PAIR_QUERIES)
        check_group(call, root, "recovery/partial.py", "python", "def café():\r\n    pass\r\nvalue = )\r\n",
                    [("recovered-tree", "(ERROR) @error\n(function_definition) @fn",
                      [hit(("error", "value = )")), hit(("fn", "def café():\r\n    pass"), pattern=1)])],
                    syntax_errors=True)

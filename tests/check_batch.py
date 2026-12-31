"""Exercise the batch contract against the real server and independent single searches."""

import json
from contextlib import contextmanager
import csv
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from check_workspace import deny_read, session, wire_session, write


def query(item_id, text="(identifier) @name", language="python", **limits):
    return dict(id=item_id, language=language, query=text, **limits)


def params(queries, **scope):
    return {"name": "batch_search", "arguments": {"paths": ["."], "queries": queries, **scope}}


def batch(call, queries, **scope):
    data = call("batch_search", **params(queries, **scope)["arguments"])
    # Clipping and per-query errors must preserve every item, including empty tails.
    ids = [item["id"] for item in data["items"]]
    expected = [q["id"] for q in queries]
    assert ids == expected, (ids, expected)
    return data


def complete(data):
    assert not data["incomplete"] and not data["truncated"] and not data["deadlineExceeded"], data
    return data["items"]


def equivalent(call, queries, paths, expected_hits=None, **limits):
    data = batch(call, queries, paths=paths, deadlineMs=120000, **limits)
    results = complete(data)
    for item, spec in zip(results, queries):
        if expected_hits is not None:
            path, text = expected_hits[spec["id"]]
            match, = item["matches"]
            capture, = match["captures"]
            assert match["path"] == path and match["patternIndex"] == 0 and not match["capturesTruncated"], match
            assert capture == dict(name="n", text=text, textTruncated=False,
                                   range=dict(startByte=0, endByte=len(text), startRow=0, endRow=0,
                                              startColumn=0, endColumn=len(text))), capture
            assert not item["hasSyntaxErrors"] and not item["incomplete"] and not item["truncated"], item
        single = call(paths=paths, **{k: v for k, v in spec.items() if k != "id"})
        assert not (single["truncated"] or single["incomplete"])
        assert item["hasSyntaxErrors"] == single["hasSyntaxErrors"]
        # Compare complete match multisets, preserving capture order and duplicate matches.
        def canonical(matches):
            return sorted(json.dumps(m, sort_keys=True) for m in matches)
        assert canonical(item["matches"]) == canonical(single["matches"])
    return data["stats"]


def check_limits(call):
    q = query("one")
    invalid = [
        {"queries": []}, {"queries": [q] * 2}, {"queries": [None]}, {"queries": ["x"]},
        {"queries": [dict(q, paths=["."])]}, {"queries": [{"id": "x", "query": "(_)"}]},
        {"queries": [dict(q, id="")]}, {"queries": [dict(q, id="a" * 129)]},
        {"queries": [dict(q, id=str(i)) for i in range(17)]},
        {"queries": [dict(q, id=str(i), query=";" + "a" * 65535) for i in range(5)]},
        {"queries": [dict(q, maxMatches=0)]}, {"maxTotalMatches": 201}, {"maxFiles": 10001},
        {"deadlineMs": 0}, {"maxResponseBytes": 131071}, {"sort": "discovery"},
        {"paths": ["src", "../bad"]}, {"exclude": ["../bad"]},
        {"queries": [dict(q, language="unknown")], "include": ["../bad"]},
    ]
    for args in invalid:
        result = call("batch_search", **{"queries": [q], "paths": ["."], **args})
        assert result.get("isError"), args


def check_configured_limit(executable, root):
    for maximum, options in ((16, ()), (1, ("--max-batch-queries", "1")),
                             (23, ("--max-batch-queries", "23")), (64, ("--max-batch-queries", "64"))):
        queries = [query(str(i)) for i in range(maximum + 1)]
        with wire_session(executable, root, *options) as (_, _, request):
            tools = request("tools/list", {})["tools"]
            tool, = [tool for tool in tools if tool["name"] == "batch_search"]
            assert tool["inputSchema"]["properties"]["queries"]["maxItems"] == maximum
            assert tool["outputSchema"]["properties"]["items"]["maxItems"] == maximum
            assert tool["outputSchema"]["properties"]["diagnostics"]["maxItems"] == 16
            for count in (maximum, maximum + 1):
                arguments = params(queries[:count])
                mcp = request("tools/call", arguments)
                cli = subprocess.run([executable, "--workspace-root", root, *options,
                                      "call", "batch_search", "--args", "-"],
                                     input=json.dumps(arguments["arguments"]).encode(), capture_output=True, timeout=10)
                if count == maximum:
                    items = complete(mcp["structuredContent"])
                    assert [item["id"] for item in items] == [q["id"] for q in queries[:count]]
                    assert cli.returncode == 0 and json.loads(cli.stdout) == mcp["structuredContent"]
                else:
                    assert mcp["isError"] and "Invalid list for queries" in mcp["content"][0]["text"]
                    assert cli.returncode == 1 and b"Invalid list for queries" in cli.stderr
    for invalid in ("0", "65", "1.5", "invalid"):
        cli = subprocess.run([executable, "--max-batch-queries", invalid, "call", "languages"], capture_output=True)
        assert cli.returncode == 2 and not cli.stdout and b"--max-batch-queries" in cli.stderr


def check_search(executable, root):
    paths = ["src", "src/nested", "src/z.py", "src"]
    queries = [query("names"), query("second", "((identifier) @n (#eq? @n \"target\"))"),
               query("cpp", "(identifier) @name", "cpp"), query("absent", "(class_definition) @c")]
    write(root, "src/z.py", "target = 1\n")
    write(root, "src/nested/a.py", "é = target\n")
    write(root, "src/b.cpp", "int main() {}")
    write(root, "src/.gitignore", "skip.py\n")
    write(root, "src/skip.py", "skip")
    write(root, "src/blob.py", b"\0")
    with session(executable, root) as call:
        check_limits(call)
        write(root, "mixed/small.py", "visible")
        with write(root, "mixed/large.cpp", "").open("wb") as output:
            output.truncate(8 * 1024 * 1024 + 1)
        data = batch(call, [query("python"), query("cpp1", language="cpp"), query("cpp2", language="cpp")],
                     paths=["mixed"])
        assert data["incomplete"] and [d["path"] for d in data["diagnostics"]] == ["mixed/large.cpp"], data
        py, *cpp = data["items"]
        single = call(paths=["mixed"])
        assert not single["incomplete"] and not py["incomplete"] and py["matches"] == single["matches"], data
        assert len(py["matches"]) == 1 and all(item["incomplete"] and not item["matches"] for item in cpp), data
        stats = equivalent(call, queries, paths)
        assert stats == dict(filesVisited=4, filesRead=4, filesParsed=3, treeBuilds=3, queryExecutions=7), stats
        bad = [query("language", "(_)", "missing"), query("syntax", "(missing_type)"), query("empty", ""),
               query("predicate", '((identifier) @i (#match? @i "x"))')]
        data = batch(call, [queries[0], *bad, queries[-1]], paths=paths)
        assert data["incomplete"] and not data["truncated"]
        good, *failed, empty = data["items"]
        assert len(good["matches"]) == 3 and not good["incomplete"]
        assert all(item["error"]["message"] and item["incomplete"] and not item["matches"] for item in failed)
        assert all("byteOffset" in item["error"] for item in failed[1:])
        assert not empty["incomplete"] and not empty["truncated"] and empty["matches"] == []
        assert batch(call, bad)["stats"]["filesVisited"] == 0

        data = batch(call, queries, paths=paths, maxFiles=1)
        assert data["incomplete"] and data["stats"]["filesVisited"] == 1 and data["diagnostics"]
        data = batch(call, queries, paths=["src/nested", "missing"], exclude=["**/z.py"])
        assert data["incomplete"] and data["diagnostics"] and data["items"][0]["matches"]
        for value in ["fresh", "changed"]:
            write(root, "src/z.py", value)
            item, = complete(batch(call, [queries[0]], paths=["src/z.py"]))
            assert [m["captures"][0]["text"] for m in item["matches"]] == [value]
        (root / "src/z.py").unlink()
        item, = complete(batch(call, [queries[0]], paths=["src"], include=["z.py"]))
        assert not item["matches"]
        if os.name != "nt":
            # The child runs in root.parent. Remove write permission on its cwd and the full scope.
            files = [p for p in root.rglob("*") if p.is_file()]
            directories = [root.parent, root, *(p for p in root.rglob("*") if p.is_dir())]
            for p in files:
                p.chmod(0o444)
            for p in directories:
                p.chmod(0o555)
            try:
                stats = equivalent(call, queries, ["src"])
                assert stats["filesParsed"] == 2
                assert set(root.rglob("*")) == set(files + directories[2:])
            finally:
                for p in directories:
                    p.chmod(0o755)
                for p in files:
                    p.chmod(0o644)


def check_order(executable, root):
    paths = ["order"]
    names = ["z", "\U0001f600", "\ue000", "b", "a", "é"]
    queries = [query("first", "(identifier) @x\n(identifier) @y", maxMatches=7),
               query("second"), query("third")]
    previous = None
    for workers in (1, 2, 4, 8):
        # Reverse fixture creation order between runs and vary per-file parse cost.
        names.reverse()
        for name in names:
            write(root, f"order/{name}.py", "a = b\n#" + "x" * (1000 * ord(name[0]) % 100000))
        with session(executable, root, "--batch-workers", str(workers)) as call:
            # The clipped prefix below never reaches the non-ASCII names.
            # U+E000 precedes U+1F600 in UTF-8, but follows it in UTF-16.
            ordered, = complete(batch(call, [query("all")], paths=paths))
            hits = [(m["path"], m["captures"][0]["text"]) for m in ordered["matches"]]
            assert hits == [(f"order/{name}.py", value) for name in sorted(names, key=str.encode)
                            for value in ("a", "b")], (workers, hits)
            data = batch(call, queries, paths=paths, maxTotalMatches=9)
            assert data["truncated"] and not data["incomplete"]
            items = data["items"]
            assert [len(i["matches"]) for i in items] == [7, 2, 0] and all(i["truncated"] for i in items)
            keys = [(m["path"], m["captures"][0]["range"]["startByte"], m["patternIndex"])
                    for m in items[0]["matches"]]
            assert keys == [("order/a.py", 0, 0), ("order/a.py", 0, 1), ("order/a.py", 4, 0),
                            ("order/a.py", 4, 1), ("order/b.py", 0, 0), ("order/b.py", 0, 1),
                            ("order/b.py", 4, 0)], keys
            assert [(m["path"], m["captures"][0]["text"]) for m in items[1]["matches"]] == [
                ("order/a.py", "a"), ("order/a.py", "b")]
            assert previous is None or previous == data
            previous = data
        for name in names:
            (root / f"order/{name}.py").unlink()


def check_item_limits(executable, root):
    write(root, "ties.py", "f(a,b,c,d)")
    write(root, "repeat.py", "x\n" * 11000 + "winner")
    tie = "(argument_list (identifier) @first (identifier) @second)"
    repeated = "(module (expression_statement (identifier) @n)+)"
    with session(executable, root) as call:
        result = batch(call, [query("ties", tie, maxMatches=4)], paths=["ties.py"])
        item, = result["items"]
        assert not result["incomplete"] and result["truncated"] and item["truncated"], result
        assert [[c["text"] for c in m["captures"]] for m in item["matches"]] == [
            ["a", "b"], ["a", "c"], ["a", "d"], ["b", "c"]]
        result = batch(call, [query("repeat", repeated), query("literal", '((identifier) @n (#eq? @n "winner"))')],
                       paths=["repeat.py"])
        failed, good = result["items"]
        assert result["incomplete"] and not result["truncated"] and not result["deadlineExceeded"], result
        assert failed["incomplete"] and not failed["matches"] and not good["incomplete"], result
        match, = good["matches"]
        capture, = match["captures"]
        assert capture["text"] == "winner" and match["path"] == "repeat.py", match
        diagnostic = dict(path="repeat.py", message="Source tree exceeds the node limit for repeated captures")
        assert result["diagnostics"] == [diagnostic], result
        single = call(paths=["repeat.py"], query=repeated)
        assert single["incomplete"] and not single["matches"] and single["diagnostics"] == [diagnostic], single
        mixed = "(identifier) @short\n(list (integer)+ @repeat)"
        assert call("query_validate", query=mixed)["valid"]
        for selector in (dict(path="repeat.py"), dict(source="x\n" * 11000 + "winner")):
            error = call(query=mixed, **selector)
            assert error["isError"] and error["content"][0]["text"] == diagnostic["message"]
        assert not call(path="repeat.py", query='((identifier) @n (#eq? @n "winner"))')["incomplete"]


def check_retention(executable, root):
    # Exercise a partial buffer, an exact fill and a flush followed by a
    # remainder on the same file. A cutoff must not leak into the next query.
    counts = (15, 16, 17, 33)
    for count in counts:
        write(root, f"buffers/{count}.py", "name = 1\n"*count)
    with session(executable, root, "--workers", "4") as call:
        specs = [query("first", "(identifier) @n", maxMatches=16), query("second", "(integer) @i", maxMatches=100)]
        data = batch(call, specs, paths=["buffers"], maxTotalMatches=100)
        first, second = data["items"]
        assert not data["incomplete"] and first["truncated"] and not second["truncated"]
        expected = [(f"buffers/{n}.py", row) for n in counts for row in range(n)]
        for item, limit in [(first, 16), (second, len(expected))]:
            assert [(m["path"], m["captures"][0]["range"]["startRow"]) for m in item["matches"]] == expected[:limit]

    # The definition's match can finish after the body fills the buffer. Its
    # first range ties the function name's identifier, but its pattern sorts first.
    write(root, "late.py", "def winner():\n" + "    x = y\n" * 100 + "    return x\n")
    late = query("late", "(function_definition name: (identifier) @fn body: (block (return_statement)))\n"
                         "(identifier) @name")
    with session(executable, root) as call:
        result = batch(call, [late], paths=["late.py"], maxTotalMatches=1)
        item, = result["items"]
        hit, = item["matches"]
        assert item["truncated"] and not item["incomplete"] and hit["patternIndex"] == 0, item
        assert [(c["name"], c["text"]) for c in hit["captures"]] == [("fn", "winner")]

    numbers = "[" + ",".join(map(str, range(65))) + "]\n"
    for name in ("z", "a", "\u00e9"):
        write(root, f"retention/{name}.py", "f(a,b,c,d)\n'" + "x" * 1400 + "'\n" + numbers)
    specs = [query("ties", "(argument_list (identifier) @x (identifier) @y)"),
             query("no-captures", "(identifier)"), query("clipped", "(string) @s"),
             query("capture-limit", "(list . " + " . ".join(["(integer) @n"] * 65) + " .)")]

    def order(match):
        ranges = tuple((c["range"]["startByte"], c["range"]["endByte"], c["name"].encode())
                       for c in match["captures"])
        first = ranges[0][:2] if ranges else (0, 0)
        return match["path"].encode(), first, match["patternIndex"], ranges, match["capturesTruncated"]

    paths = ["retention"]
    with session(executable, root, "--workers", "1") as call:
        long_name = "n" * 24000
        repeated = "(module (expression_statement (identifier) @" + long_name + ")+)"
        write(root, "names.py", "x\n" * 16)
        single = call(path="names.py", query=repeated)
        bounded = batch(call, [query("names", repeated)], paths=["names.py"], maxResponseBytes=131072)
        for item in (single, bounded["items"][0]):
            assert item["truncated"] and not item["incomplete"] and item["matches"] == [], item
        large = batch(call, [query("names", repeated)], paths=["names.py"])
        match, = complete(large)[0]["matches"]
        assert [capture["name"] for capture in match["captures"]] == [long_name] * 16
        complete_matches = [sorted(call(paths=paths, query=spec["query"])["matches"], key=order) for spec in specs]
        unbounded = batch(call, specs, paths=paths)
        assert [item["matches"] for item in unbounded["items"]] == complete_matches
        assert not unbounded["incomplete"]
        assert len(complete_matches[-1]) == 3 and all(m["capturesTruncated"] for m in complete_matches[-1])
    for workers in (1, 2, 4, 8):
        with session(executable, root, "--workers", str(workers)) as call:
            for local, total in [((4, 2, 2, 2), 5), ((18, 15, 3, 3), 39), ((20, 20, 20, 20), 1), ((4, 2, 2, 2), 9)]:
                data = batch(call, [dict(spec, maxMatches=count) for spec, count in zip(specs, local)],
                             paths=paths, maxTotalMatches=total)
                remaining = total
                for actual, matches, count in zip(data["items"], complete_matches, local):
                    expected = matches[:min(remaining, count)]
                    remaining -= len(expected)
                    clipped = any(m["capturesTruncated"] or any(c["textTruncated"] for c in m["captures"])
                                  for m in expected)
                    assert actual["matches"] == expected
                    assert actual["truncated"] == (len(expected) < len(matches) or clipped)
                    assert not actual["incomplete"] and not actual["hasSyntaxErrors"]
                assert data["stats"] == unbounded["stats"] and data["diagnostics"] == []
                assert data["truncated"] == any(item["truncated"] for item in data["items"])


def check_byte_prefix(executable, root):
    # A single large hit fills the byte budget with capture text alone. The
    # smaller, higher-priority file can arrive after the large file was pruned.
    pattern = "(list . " + " . ".join(["(identifier) @n"] * 64) + " .)"
    large = "[" + ",".join(["x" * 1024] * 64) + "]\n"
    small = "[" + ",".join(["y"] * 64) + "]\n"
    write(root, "budget/m.py", large * 8 + "'later'\n")
    write(root, "budget/a.py", small)
    write(root, "budget/z.py", small + "broken =\n")
    paths = ["budget/m.py", "budget/z.py", "budget/a.py"]
    lists = query("lists", pattern)
    strings = query("strings", "(string) @s")
    for workers in (1, 4):
        with session(executable, root, "--workers", str(workers)) as call:
            full = batch(call, [lists, strings], paths=paths)
            first, second = complete(full)
            assert len(first["matches"]) == 10 and first["matches"][0]["path"] == "budget/a.py"
            assert len(second["matches"]) == 1
            for local, total, counts in ((10, 200, (1, 0)), (4, 4, (1, 0)), (1, 2, (1, 1))):
                data = batch(call, [dict(lists, maxMatches=local), strings], paths=paths,
                             maxTotalMatches=total, maxResponseBytes=131072)
                assert data["stats"] == full["stats"] and not data["diagnostics"]
                assert data["truncated"] and not data["incomplete"] and not data["deadlineExceeded"]
                for item, original, count in zip(data["items"], full["items"], counts):
                    assert item["matches"] == original["matches"][:count]
                    assert item["truncated"] == (count < len(original["matches"]))
                    assert item["hasSyntaxErrors"] and not item["incomplete"]


def check_wire_boundary(executable, root):
    write(root, "wire-boundary.py", ("'\U0001f603\u2028\t" + '\\"\u00e9' * 125 + "'\n") * 160)
    arguments = params([query("escaped", "(string) @s", maxMatches=160)], paths=["wire-boundary.py"],
                       maxResponseBytes=8 * 1024 * 1024, deadlineMs=30000)
    long_id = '\\"\u00e9' * 210
    with wire_session(executable, root) as (send, receive, _):
        def exchange(suffix, budget):
            arguments["arguments"]["maxResponseBytes"] = budget
            ident = send("tools/call", arguments, ident=long_id + suffix)
            reply, size = receive()
            assert reply["id"] == ident and size <= budget
            data = reply["result"]["structuredContent"]
            assert json.loads(reply["result"]["content"][0]["text"]) == data
            return data, size

        full, exact_size = exchange("a", 8 * 1024 * 1024)
        assert 131072 < exact_size and len(complete(full)[0]["matches"]) == 160
        assert exchange("b", exact_size) == exchange("c", exact_size + 1) == (full, exact_size)
        limited, limited_size = exchange("d", exact_size - 1)
        assert limited["truncated"] and not limited["incomplete"]
        assert limited["items"][0]["matches"] == full["items"][0]["matches"][:-1]
        assert exchange("p", limited_size) == (limited, limited_size)
        arguments["arguments"]["maxResponseBytes"] = exact_size
        cli = subprocess.run([executable, "--workspace-root", root, "call", "batch_search", "--args", "-"],
                             input=json.dumps(arguments["arguments"]).encode(), capture_output=True, timeout=10, check=True)
        assert not cli.stderr and json.loads(cli.stdout) == full

        # Truncated capture text shortens both copies of the item and aggregate flags.
        write(root, "wire-boundary.py", ("'" + "x" * 1024 + "'\n") * 100)
        for prefix, count in (("A", 100), ("B", 90)):
            arguments["arguments"]["queries"][0]["maxMatches"] = count
            full, exact_size = exchange(prefix + "e", 8 * 1024 * 1024)
            assert full["truncated"] and len(full["items"][0]["matches"]) == count
            assert exchange(prefix + "f", exact_size) == (full, exact_size)
            limited, _ = exchange(prefix + "g", exact_size - 1)
            assert limited["items"][0]["matches"] == full["items"][0]["matches"][:-1]


@contextmanager
def deny_synchronize(path):
    account = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"])
    sid = "*" + next(csv.reader([account.decode("ascii", errors="replace").strip()]))[-1]
    subprocess.run(["icacls", path, "/deny", sid + ":(S)"], check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["icacls", path, "/remove:d", sid], check=True, capture_output=True)


def check_unreadable_selectors(executable, root):
    if os.name != "nt" and os.geteuid() == 0:
        print("Unreadable-file check requires an unprivileged POSIX user")
        return
    queries = [query("python"), query("c", language="c")]
    with session(executable, root) as call:
        for name, python_incomplete in [("ignored.txt", False), ("locked.py", True)]:
            path = write(root, "access/" + name, "locked\n")
            selector = "access/" + name
            diagnostic = [{"path": selector, "message": "Cannot open selected workspace entry"}] if python_incomplete else []
            restrictions = [deny_read, deny_synchronize] if os.name == "nt" else [deny_read]
            for restrict in restrictions:
                with restrict(path):
                    batch_result = call("batch_search", queries=queries, paths=[selector])
                    scope_result = call(paths=[selector])
                    for result in (batch_result, scope_result):
                        assert result["incomplete"] == python_incomplete and result["diagnostics"] == diagnostic, result
                    assert [item["incomplete"] for item in batch_result["items"]] == [python_incomplete, False], batch_result
                    assert not scope_result["matches"] and batch_result["stats"]["filesVisited"] == 0
                    if python_incomplete:
                        filtered = call("batch_search", queries=queries, paths=[selector], exclude=["**/locked.py"])
                        assert not filtered["incomplete"] and not filtered["diagnostics"], filtered


def check_wire(executable, root):
    write(root, "text.py", ("'" + '\\"' * 550 + "'\n") * 200)
    write(root, "heavy/task.py", "a=b\n" * 250000)
    write(root, "quick.py", "quick")
    heavy = params([query(str(i)) for i in range(16)], paths=["heavy"])
    with wire_session(executable, root) as (send, receive, request):
        sent = send("tools/call", params([query("strings", "(string) @s", maxMatches=200)],
                                         paths=["text.py"], maxResponseBytes=131072))
        reply, size = receive()
        assert reply["id"] == sent and size <= 131072
        data = reply["result"]["structuredContent"]
        assert json.loads(reply["result"]["content"][0]["text"]) == data
        assert data["truncated"] and not data["incomplete"]
        assert 0 < len(data["items"][0]["matches"]) < 200
        data = request("tools/call", params([query("deadline")], paths=["heavy"], deadlineMs=5))["structuredContent"]
        assert data["incomplete"] and data["deadlineExceeded"] and data["items"][0]["incomplete"]
        active = send("tools/call", heavy)
        assert request("ping", {}) == {}
        small = request("tools/call", {"name": "structural_search", "arguments": {
            "language": "python", "query": "(identifier) @n", "paths": ["quick.py"]}})
        assert small["structuredContent"]["matches"][0]["captures"][0]["text"] == "quick"
        other = send("tools/call", heavy)
        busy, _ = receive()
        assert busy["id"] == other and busy["error"]["code"] == -32001
        invalid = send("tools/call", params([query("bad")], include=["../invalid"]))
        rejected, _ = receive()
        assert rejected["id"] == invalid and rejected["error"]["code"] == -32001
        send("notifications/cancelled", {"requestId": active}, notify=True)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            req = send("tools/call", params([query("small")], paths=["quick.py"]))
            reply, _ = receive()
            assert req == reply["id"], "Cancelled batch published a response"
            if "result" in reply:
                assert complete(reply["result"]["structuredContent"])[0]["matches"]
                break
            assert reply["error"]["code"] == -32001
            time.sleep(0.01)
        else:
            raise AssertionError("Cancelled batch did not release its workers")
        send("tools/call", heavy)  # Closing stdin cancels and joins this batch.


CORPUS_CASES = ((1000, 16), (10000, 2))


def corpus_files(count, query_count):
    for i in range(count):
        # Sparse, distinct hits allow exact comparison with unsorted single searches under their limits.
        yield f"{count}/{i // 100}/{i}.py", f"hit{i}\n".encode() if i < query_count else b"pass\n"


def corpus_queries(query_count):
    return [query(str(i), f'((identifier) @n (#eq? @n "hit{i}"))') for i in range(query_count)]


def corpus(executable, root):
    for count, query_count in CORPUS_CASES:
        for path, data in corpus_files(count, query_count):
            write(root, path, data)
        with session(executable, root) as call:
            stats = equivalent(call, corpus_queries(query_count), [str(count), f"{count}/0", str(count)],
                               {str(i): (f"{count}/0/{i}.py", f"hit{i}") for i in range(query_count)})
            assert stats == dict(filesVisited=count, filesRead=count, filesParsed=count,
                                 treeBuilds=count, queryExecutions=count * query_count)


if __name__ == "__main__":
    executable = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "workspace"
        root.mkdir()
        if sys.argv[2] == "corpus":
            corpus(executable, root)
        else:
            check_configured_limit(executable, root)
            check_search(executable, root)
            check_order(executable, root)
            check_item_limits(executable, root)
            check_retention(executable, root)
            check_unreadable_selectors(executable, root)
            check_wire(executable, root)
            check_byte_prefix(executable, root)
            check_wire_boundary(executable, root)

"""Exercise search admission, cancellation and deadlines through a live MCP connection."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_batch import params, query
from check_workspace import (captures, check_invalid_workspace, checked_project, project_params, release_params,
                             session, wire_session, write)


def search(**args):
    return {"name": "structural_search", "arguments": {
        "language": "python", "query": "(identifier) @name", **args}}


def cancel(send, request_id):
    send("notifications/cancelled", {"requestId": request_id}, notify=True)


def check_deadlines(executable, root):
    with wire_session(executable, root, "--workers", "1") as (send, receive, request):
        # A UTF-8 identifier straddles the parser's 64 KiB input checkpoint.
        prefix = "#" + "x" * 65533 + "\n"
        content = request("tools/call", search(source=prefix + "\u03c0 = 1"))["structuredContent"]
        capture = content["matches"][0]["captures"][0]
        assert capture["text"] == "\u03c0" and capture["range"]["startByte"] == 65535
        for name, arguments in [("structural_search", search(path="big.py")["arguments"]),
                                ("syntax_tree", {"language": "python", "path": "big.py"})]:
            result = request("tools/call", {"name": name, "arguments": {**arguments, "deadlineMs": 5}})
            assert result["isError"] and "deadline" in result["content"][0]["text"]

        def plan(operation, **args):
            return dict(name="symbol_search", arguments=dict(operation=operation, projectRoot=str(root), **args))

        for timed_request in [plan("metrics", file="big.py", breakdown=True, minLines=1),
                              plan("repository_map", scope="big.py"),
                              plan("dependencies", file="big.py", scope="."),
                              plan("references", file="big.py", name="missing"),
                              plan("outline", file="big.py", missingDocs=True),
                              plan("node_at", file="big.py", language="python", startByte=0),
                              plan("definitions", file="big.py"),
                              plan("definitions", file="big.py", kinds=["method", "variable", "import"]),
                              plan("outline", file="big.py"),
                              plan("outline", items=[dict(id="one", file="big.py")]),
                              plan("source", file="big.py", target="root"),
                              plan("source", items=[dict(id="one", file="big.py", target="root")]),
                              plan("tests", file="big.py", scope=".", target="root"),
                              plan("callers", impact=True, scope=".", changes=[dict(file="big.py", startByte=0)]),
                              plan("callees", file="big.py", scope=".", target="root")]:
            timed_request["arguments"]["deadlineMs"] = 5
            expired = request("tools/call", timed_request)["structuredContent"]
            assert expired["status"] == "failed" and expired["limitsReached"] == ["deadlineMs"]
        for spec in (plan("metrics", scope=".", language="python", breakdown=True),
                     plan("repository_map", scope="."),
                     plan("dependencies", file="big.py", scope="."),
                     plan("references", scope=".", language="python", name="missing"),
                     plan("definitions", file="big.py", prefix="f", missingDocs=True),
                     plan("source", items=[dict(id=str(i), file="big.py", target="root") for i in range(16)]),
                     plan("node_at", language="python", file="big.py", startByte=0),
                     plan("definitions", file="big.py"),
                     plan("definitions", file="big.py", details=True, kinds=["function", "variable"])):
            active = send("tools/call", spec)
            assert request("ping", {}) == {}
            cancel(send, active)
            if spec["arguments"]["operation"] in ("repository_map", "dependencies"):
                # With a single worker, a completed search also observes cleanup
                # of the previous graph. A control ping can overtake cleanup.
                reply = request("tools/call", search(source="resumed"))
                assert reply["structuredContent"]["matches"][0]["captures"][0]["text"] == "resumed"

        graph = send("tools/call", plan("callers", file="root.py", scope=".", target="root"))
        assert request("ping", {}) == {}
        duplicate = send("tools/call", plan("callees", file="root.py", scope=".", target="root"))
        rejected, _ = receive()
        assert rejected["id"] == duplicate and rejected["error"]["code"] == -32001, rejected
        cancel(send, graph)
        skeleton = send("tools/call", plan("outline", file="big.py"))
        assert request("ping", {}) == {}
        cancel(send, skeleton)
        running = send("tools/call", search(path="big.py"))
        for explain in (False, True):
            validation = dict(name="query_validate", arguments=dict(
                language="cpp", query="(identifier)", explain=explain, deadlineMs=20))
            result = request("tools/call", validation)
            assert result["isError"] and "deadline" in result["content"][0]["text"]
        validation["arguments"]["deadlineMs"] = 30000
        cancel(send, send("tools/call", validation))
        queued = send("tools/call", search(source="cancel_me"))
        cancel(send, queued)
        cancel(send, running)
        reply = request("tools/call", search(source="survivor"))
        assert reply["structuredContent"]["matches"][0]["captures"][0]["text"] == "survivor"
        # Closing the input with both kinds of work active must join within wire_session's grace interval.
        send("tools/call", search(path="big.py"))
        send("tools/call", params([query("batch")], paths=["big.py"], maxResponseBytes=131072))
        for _ in range(8):
            send("tools/call", search(path="big.py"))
        assert request("ping", {}) == {}


def check_capacity(executable, root, weighted):
    with wire_session(executable, root, "--workers", "1") as (send, receive, request):
        pending = [send("tools/call", search(path="big.py"))]
        if weighted:
            pending.append(send("tools/call", params([query(str(i)) for i in range(16)], paths=["big.py"])))
            # A padded workspace check costs four units but reserves only a small reply.
            # Capacity is 132 units. The single (2) and batch (6+16) leave room for 27 checks.
            check = dict(project_params(root), _meta={"padding": "x" * (3 * 65536)})
            for _ in range(27):
                pending.append(send("tools/call", check))
            extra = check
        else:
            for _ in range(32):
                pending.append(send("tools/call", project_params(root)))
            extra = search(source="overloaded")
        rejected = send("tools/call", extra)
        reply, _ = receive()
        assert reply["id"] == rejected and reply["error"]["code"] == -32001, reply
        assert request("ping", {}) == {}
        for request_id in reversed(pending):
            cancel(send, request_id)
        reply = request("tools/call", search(source="again"))
        assert reply["structuredContent"]["matches"][0]["captures"][0]["text"] == "again"


def check_races(executable, root):
    with wire_session(executable, root) as (send, receive, request):
        for i in range(60):
            current = send("tools/call", search(source="racing"))
            cancel(send, current)
            fence = send("ping", {})
            reply, _ = receive()
            if reply["id"] == current:  # Completion won before the notification was dispatched.
                assert reply["result"]["structuredContent"]["matches"]
                reply, _ = receive()
            assert reply["id"] == fence, (i, reply)
            cancel(send, current)  # A late or repeated notification cannot cancel the next request.
        assert request("tools/call", search(source="last"))["structuredContent"]["matches"]


def check_output_backpressure(executable, root):
    # A disconnected reader must wake the server even while the input pipe remains open.
    with subprocess.Popen([executable, "--workspace-root", root], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            child.stdout.close()
            child.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
            child.stdin.flush()
            assert child.wait(timeout=5) == 1
            assert b"stdio" in child.stderr.read()
        finally:
            child.kill()

    # Feed a finite stream and wait for process exit while holding the read end open.
    # A stalled final drain is a transport failure and must release both I/O threads.
    with tempfile.TemporaryFile() as frames:
        def frame(method, params, **fields):
            frames.write((json.dumps(dict(jsonrpc="2.0", method=method, params=params, **fields)) + "\n").encode())

        frame("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                 clientInfo=dict(name="test", version="1")), id=0)
        frame("notifications/initialized", {})
        for i in range(1, 193):
            frame("tools/list", {}, id=i)
        frames.seek(0)
        with subprocess.Popen([executable, "--workspace-root", root], stdin=frames,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                assert child.wait(timeout=5) == 1
                assert b"stdio" in child.stderr.read()
            finally:
                child.kill()

    # More than 16 MiB of catalog replies would overflow a stalled writer.
    # Saturate it, then drain every ID and use the same session again.
    with wire_session(executable, root) as (send, receive, request):
        catalogs = [send("tools/list", {}) for _ in range(1800)]
        search_id = send("tools/call", search(source="overloaded"))
        fence = send("ping", {})
        # Force the reader past the fence even with a buffered stdin pipe.
        send("notifications/cancelled", {"requestId": -1, "_meta": {"pad": "x" * 262144}}, notify=True)
        rejected = 0
        for ident in catalogs:
            reply, _ = receive()
            assert reply["id"] == ident
            if "error" in reply:
                rejected += 1
                assert reply["error"]["code"] == -32001
            else:
                assert reply["result"]["tools"]
        assert 0 < rejected < len(catalogs)
        reply, _ = receive()
        assert reply["id"] == search_id and reply["error"]["code"] == -32001, reply
        reply, _ = receive()
        assert reply["id"] == fence and reply["result"] == {}
        assert request("tools/call", search(source="recovered"))["structuredContent"]["matches"]


def check_session_limit(executable, root):
    def frame(request_id, method="ping"):
        return json.dumps(dict(jsonrpc="2.0", method=method, id=request_id)) + "\n"

    # Exercise the exact admission boundary in one pipe exchange.
    count = 16384
    frames = frame(0, 123) + "".join(frame(i) for i in range(1, count))
    frames += frame(count) + frame(count + 1, 123) + frame(0)
    child = subprocess.run([executable, "--workspace-root", root], input=frames, capture_output=True,
                           encoding="utf-8", timeout=15, check=True)
    records = child.stdout.splitlines()
    assert len(records) == count + 3 and not child.stderr
    for i, record in enumerate(records[1:count], 1):
        assert json.loads(record) == {"jsonrpc": "2.0", "id": i, "result": {}}, record
    for record, expected_id, code in [(records[0], 0, -32600), (records[-3], count, -32001),
                                      (records[-2], count + 1, -32001), (records[-1], 0, -32600)]:
        reply = json.loads(record)
        assert reply["id"] == expected_id and reply["error"]["code"] == code, reply


def check_scoped_prefix(executable, root):
    write(root, "prefix/one.py", "alpha\n")
    write(root, "prefix/two.py", "alpha\nbeta\n")
    write(root, "prefix/long.py", ('x = "' + 'a' * 1400 + '"\n') * 240)
    write(root, "prefix/large.py", b"x" * (8 * 1024 * 1024 + 1))
    paths = ["prefix/one.py", "prefix/two.py", "prefix/large.py"]
    missing = paths + [f"prefix/missing{i:02}.py" for i in reversed(range(20))]
    variants = [dict(paths=[paths[0]], maxMatches=1), dict(paths=[paths[1]], maxMatches=1),
                dict(paths=["prefix/long.py"], query="(string) @s", maxMatches=1),
                dict(paths=["prefix/long.py"], query="(string) @s", maxMatches=240),
                dict(paths=paths, maxMatches=2), dict(paths=missing)]
    with session(executable, root, "--workers", "1") as call:
        oracle = [call(**args) for args in variants]
    exact, overflow, clipped, byte_limited, _, diagnostics = oracle
    assert len(exact["matches"]) == len(overflow["matches"]) == 1
    assert not exact["truncated"] and overflow["truncated"]
    assert clipped["truncated"] and clipped["matches"][0]["captures"][0]["textTruncated"]
    assert byte_limited["truncated"] and 1 < len(byte_limited["matches"]) < 240
    assert diagnostics["incomplete"] and len(diagnostics["diagnostics"]) == 16
    assert [d["path"] for d in diagnostics["diagnostics"]] == paths[2:] + list(reversed(missing[-20:]))[:15]
    for workers in (2, 4, 8):
        with session(executable, root, "--workers", str(workers)) as call:
            assert [call(**args) for args in variants] == oracle

    # Determine the native order before assigning the two files their test roles.
    first, second = [f"cursor-prefix/{name}.py" for name in ("a", "b")]
    padding = "# " + "x" * 1100 + "\n"
    for path in (first, second):
        write(root, path, padding + "1\n")
    with session(executable, root, "--workers", "1") as call:
        ordered = call(paths=["cursor-prefix"], query="(integer) @number")
        first, second = [match["path"] for match in ordered["matches"]]
    arguments = dict(paths=["cursor-prefix"], deadlineMs=30000,
                     query="(integer) @number\n" + "(identifier) @name\n" * 300)
    for exhausted_at_boundary in (False, True):
        write(root, second, padding + ("name\n1\n" if exhausted_at_boundary else "1\nname\n"))
        limits = (1, 2, 3, 1000)
        with session(executable, root, "--workers", "1") as call:
            oracle = [call(**arguments, maxMatches=limit) for limit in limits]
        assert oracle[0]["matches"][0]["path"] == first
        assert oracle[0]["truncated"] and oracle[0]["incomplete"] == exhausted_at_boundary
        assert len(oracle[-1]["matches"]) == 258 and oracle[-1]["incomplete"] and not oracle[-1]["truncated"]
        for workers in (2, 4, 8):
            with session(executable, root, "--workers", str(workers)) as call:
                assert [call(**arguments, maxMatches=limit) for limit in limits] == oracle

    # Fill the independent 240 KiB entry budget exactly, then observe a cursor
    # failure at or after the first byte-limited match in the next file.
    names = [f"byte-prefix/{name}.py" for name in ("a", "b", "c")]
    for path in names:
        write(root, path, "1\n")
    with session(executable, root, "--workers", "1") as call:
        first, second, last = [match["path"] for match in call(paths=["byte-prefix"], query="(integer) @n")["matches"]]
        text_lines = ["x" * 800 for _ in range(250)]

        def write_first():
            write(root, first, "".join(f"'{line}'\n" for line in text_lines))

        def entry_bytes(matches):
            return sum(len(json.dumps(match, separators=(",", ":"))) + 1 for match in matches)

        write_first()
        rough = call(paths=[first], query="(string) @s", maxMatches=1000)
        assert rough["truncated"]
        text_lines = text_lines[:len(rough["matches"])]
        remaining = 240 * 1024 - entry_bytes(rough["matches"])
        for i in range(len(text_lines) - 1, len(text_lines) - 10, -1):
            add = min(remaining, 140)
            text_lines[i] += "x" * add
            remaining -= add
        assert remaining == 0
        write_first()
        query_text = "(string) @s\n(integer) @number\n" + "(identifier) @name\n" * 300
        exact = call(paths=[first], query=query_text, maxMatches=1000)
        assert entry_bytes(exact["matches"]) == 240 * 1024 and not exact["truncated"]
    write(root, last, b"x" * (8 * 1024 * 1024 + 1))
    for exhausted_at_boundary in (False, True):
        write(root, second, padding + ("name\n1\n" if exhausted_at_boundary else "1\nname\n"))
        with session(executable, root, "--workers", "1") as call:
            prefix = call(paths=["byte-prefix"], query=query_text, maxMatches=1000)
        assert prefix["matches"] == exact["matches"] and prefix["diagnostics"] == []
        assert prefix["truncated"] and prefix["incomplete"] == exhausted_at_boundary
        for workers in (2, 4, 8):
            with session(executable, root, "--workers", str(workers)) as call:
                assert call(paths=["byte-prefix"], query=query_text, maxMatches=1000) == prefix


def check_scoped_owners(executable, root):
    write(root, "short/one.py", "survivor\n")
    write(root, "medium.py", b"a=b\n" * 12000)
    with wire_session(executable, root, "--workers", "2") as (send, receive, request):
        batch = send("tools/call", params([query("batch")], paths=["medium.py"]))
        first = send("tools/call", search(paths=["big.py"]))
        second = send("tools/call", search(paths=["short"]))
        cancel(send, first)
        received = {}
        for _ in range(2):
            reply, _ = receive()
            received[reply["id"]] = reply["result"]["structuredContent"]
        assert received.keys() == {batch, second}
        assert received[batch]["items"][0]["matches"]
        assert received[second]["matches"][0]["captures"][0]["text"] == "survivor"

        result = request("tools/call", search(paths=["big.py"], deadlineMs=5))
        assert result["isError"] and "deadline" in result["content"][0]["text"]
        write(root, "short/one.py", "updated\n")
        data = request("tools/call", search(paths=["short"]))["structuredContent"]
        assert data["matches"][0]["captures"][0]["text"] == "updated"
        send("tools/call", params([query("batch")], paths=["big.py"], maxResponseBytes=131072))
        send("tools/call", search(paths=["big.py"]))
        send("tools/call", search(paths=["big.py"]))
        assert request("ping", {}) == {}  # EOF while both coordinators and the sequential fallback are active.


def check_project_registry(executable, root):
    projects = [root / f"project-{i}" for i in range(65)]
    for idx, project in enumerate(projects):
        write(project, "worker.py", f"marker_{idx}\n")
    mode = ("--workspace-mode", "multi-project")
    with wire_session(executable, root, *mode) as first_wire, wire_session(executable, root, *mode) as second_wire:
        first = checked_project(first_wire[2], projects[0])
        second = checked_project(second_wire[2], projects[1])
        assert first != second
        check_invalid_workspace(second_wire[2]("tools/call", release_params(first)))
        for wire, identifier in ((first_wire, first), (second_wire, first)):
            wire[0]("tools/call", search(path="worker.py", workspaceId=identifier), ident="same-request")
        ok, _ = first_wire[1]()
        bad, _ = second_wire[1]()
        assert ok["id"] == bad["id"] == "same-request"
        assert captures(ok["result"]["structuredContent"]) == [("worker.py", "marker_0")]
        check_invalid_workspace(bad["result"])
        recovered = second_wire[2]("tools/call", search(path="worker.py", workspaceId=second))
        assert captures(recovered["structuredContent"]) == [("worker.py", "marker_1")]
    for same_project in (True, False):
        with wire_session(executable, root, "--workspace-mode", "multi-project", "--workers", "2") as wire:
            send, receive, request = wire
            first = checked_project(request, projects[0])
            for project in projects[1:63]:
                checked_project(request, project)
            pending = {send("tools/call", project_params(projects[63])),
                       send("tools/call", project_params(projects[63 if same_project else 64]))}
            matches, errors = [], []
            for _ in range(2):
                result, _ = receive()
                pending.remove(result["id"])
                reply = result["result"]
                if reply.get("isError"):
                    errors.append(reply["content"][0]["text"])
                else:
                    matches.append(reply["structuredContent"]["workspaceId"])
            assert len(set(matches)) == 1 and len(errors) == (0 if same_project else 1), (matches, errors)
            if same_project:
                rejected = request("tools/call", project_params(projects[64]))
                errors.append(rejected["content"][0]["text"])
                assert rejected["isError"]
            assert "registry at capacity" in errors[0]
            payload = request("tools/call", search(path="worker.py", workspaceId=first))["structuredContent"]
            assert captures(payload) == [("worker.py", "marker_0")]
            release = release_params(first)
            assert request("tools/call", release)["structuredContent"] == {"released": True}
            check_invalid_workspace(request("tools/call", release))
            check_invalid_workspace(request("tools/call", search(path="worker.py", workspaceId=first)))
            # The session remains open during rename, removal and replacement, including on Windows.
            moved = root / "moved"
            projects[0].rename(moved)
            projects[0].mkdir()
            empty = checked_project(request, projects[0])
            assert empty != first
            assert request("tools/call", release_params(empty))["structuredContent"] == {"released": True}
            projects[0].rmdir()
            moved.rename(projects[0])
            fresh = checked_project(request, projects[0])
            assert fresh not in (empty, first)
            check_invalid_workspace(request("tools/call", release))
            assert checked_project(request, projects[0]) == fresh


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        workspace = Path(temp) / "workspace"
        write(workspace, "root.py", "def root(): pass\n")
        write(workspace, "big.py", b"a=b\n" * 450000)
        program = str(Path(sys.argv[1]).resolve())
        check_deadlines(program, workspace)
        for use_cost in (False, True):
            check_capacity(program, workspace, use_cost)
        check_races(program, workspace)
        check_output_backpressure(program, workspace)
        check_session_limit(program, workspace)
        check_scoped_prefix(program, workspace)
        check_scoped_owners(program, workspace)
        check_project_registry(program, workspace)

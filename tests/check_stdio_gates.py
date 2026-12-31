"""Exercise the real stdio loop with a controlled search or publication barrier."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Timer
import time

from check_batch import params, query
from check_concurrency import cancel, search
from check_workspace import (captures, check_invalid_workspace, checked_project, project_params, release_params,
                             wire_session, write)


def await_path(path):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if path.exists():
            return
        time.sleep(0.002)
    raise AssertionError(f"Did not reach {path.name} barrier")


@contextmanager
def probe(driver, root, mode, workers, expected_status=0, profile=None, prefix=()):
    with tempfile.TemporaryDirectory() as tmp:
        gate = Path(tmp)
        processes = []
        env = dict(os.environ, TREEMCP_TEST_GATE=mode, TREEMCP_TEST_GATE_DIR=tmp)
        if profile is not None:
            env["TREEMCP_SEARCH_PROFILE_DIR"] = str(profile)
        with wire_session(driver, root, "--workers", str(workers), env=env, process=processes.append,
                          expected_status=expected_status, prefix=prefix) as wire:
            timeout = Timer(12, processes[0].kill)
            timeout.start()
            try:
                yield wire, gate, processes[0]
            finally:
                (gate / "release").touch()
                (gate / "other-release").touch()
                timeout.cancel()
        if mode == "glob-count":
            assert int((gate / "glob-count").read_text()) == 256


def success(request):
    hit = request("tools/call", search(source="survivor"))["structuredContent"]["matches"]
    assert hit[0]["captures"][0]["text"] == "survivor"


def result_for(receive, ident):
    reply, size = receive()
    assert reply["id"] == ident, reply
    return reply["result"], size


def data(result):
    payload = result["structuredContent"]
    assert payload == json.loads(result["content"][0]["text"])
    return payload


def deadline(result):
    assert result["isError"] and result["content"][0]["text"] == "Request deadline exceeded", result


def partial(result):
    payload = data(result)
    assert payload["incomplete"] and payload["deadlineExceeded"], payload
    assert [(item["id"], item["incomplete"]) for item in payload["items"]] == [("first", True), ("second", True)]
    return payload


def check_stop(driver, root):
    specifications = {
        "compile": [
            {"name": "query_validate", "arguments": {"language": "python", "query": "(identifier)"}},
            search(source="old"),
            params([query("first"), query("second")], paths=["src"]),
        ],
        "read": [search(path="src/one.py"), params([query("first"), query("second")], paths=["src"])],
    }
    for mode, calls in specifications.items():
        for spec in calls:
            for expired in (False, True):
                with probe(driver, root, mode, 1) as ((send, receive, request), gate, _):
                    arguments = dict(spec["arguments"], deadlineMs=350 if expired else 10000)
                    ident = send("tools/call", dict(spec, arguments=arguments))
                    await_path(gate / "entered")
                    if expired:
                        time.sleep(0.4)
                    else:
                        cancel(send, ident)
                    assert request("ping", {}) == {}
                    (gate / "release").touch()
                    if expired:
                        result, _ = result_for(receive, ident)
                        (partial if spec["name"] == "batch_search" else deadline)(result)
                    success(request)


def check_failures(driver, root):
    batch = params([query("next")], paths=["src"])
    cases = [("compile-failure", search(source="original"), 1),
             ("compile-failure", batch, 1),
             ("file-failure", batch, 1),
             ("file-failure", search(paths=["src"]), 2)]
    for mode, spec, workers in cases:
        for cancelled in (False, True):
            with probe(driver, root, mode, workers) as ((send, receive, request), gate, _):
                ident = send("tools/call", spec)
                await_path(gate / "entered")
                if cancelled:
                    cancel(send, ident)
                assert request("ping", {}) == {}
                (gate / "release").touch()
                if not cancelled:
                    reply, _ = receive()
                    assert reply["id"] == ident and reply["error"]["code"] == -32603, reply
                success(request)
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    next_id = send("tools/call", batch)
                    reply, _ = receive()
                    assert reply["id"] == next_id, reply
                    if "result" in reply:
                        assert data(reply["result"])["items"][0]["matches"]
                        break
                    assert reply["error"]["code"] == -32001
                    time.sleep(0.01)
                else:
                    raise AssertionError("Faulted batch retained the coordinator slot")


def check_eof(driver, root):
    with probe(driver, root, "read", 1) as ((send, _, request), gate, process):
        send("tools/call", search(path="src/one.py"))
        await_path(gate / "entered")
        assert request("ping", {}) == {}
        process.stdin.close()
        time.sleep(0.1)
        assert process.poll() is None
        (gate / "release").touch()


def check_owner_isolation(driver, root):
    write(root, "other.py", "other_owner\n")
    batch = params([query("fault")], paths=["src"])
    other = search(paths=["other.py"], query="(identifier) @other")
    with probe(driver, root, "file-failure", 4) as ((send, receive, _), gate, _):
        fault_id = send("tools/call", batch)
        await_path(gate / "entered")
        other_id = send("tools/call", other)
        await_path(gate / "other-entered")
        (gate / "release").touch()
        reply, _ = receive()
        assert reply["id"] == fault_id and reply["error"]["code"] == -32603, reply
        (gate / "other-release").touch()
        result, _ = result_for(receive, other_id)
        assert data(result)["matches"][0]["captures"][0]["text"] == "other_owner"


def check_queue_failure(driver, root):
    batch = params([query("batch")], paths=["src"])
    for fatal in (False, True):
        mode = "queue-fatal" if fatal else "queue-once"
        with probe(driver, root, mode, 2, int(fatal)) as ((send, receive, request), gate, process):
            if fatal:
                send("tools/call", batch, ident='queue "\n\u03c0')
                await_path(gate / "transport-failed")
                assert process.stdout.read() == b""  # stdin is still open
            else:
                # The cumulative cost exceeds admission if these failed publications leak their reservations.
                for index in range(33):
                    ident = send("tools/call", batch, ident=f'queue "\n\u03c0-{index}')
                    reply, _ = receive()
                    assert reply["id"] == ident and reply["error"]["code"] == -32603, reply
                assert data(request("tools/call", batch))["items"][0]["matches"]
                assert request("ping", {}) == {}


def check_post_failure(driver, root):
    batch = params([query("batch")], paths=["src"], deadlineMs=300000)
    cases = [("post-failure", "continue"), ("post-failure", "cancel"),
             ("post-failure", "eof"), ("ready-eof", "eof")]
    if sys.platform == "linux" and sys.maxsize > 2**32:
        cases.append(("post-oom", "continue"))
    for mode, action in cases:
        with probe(driver, root, mode, 2) as ((send, receive, request), gate, process):
            ident = send("tools/call", batch)
            await_path(gate / "entered")
            if action == "eof":
                process.stdin.close()
                await_path(gate / "eof")
                assert process.poll() is None
            elif action == "cancel":
                cancel(send, ident)
                assert request("ping", {}) == {}
            (gate / "release").touch()
            started = time.monotonic()
            if action != "cancel":
                result, _ = result_for(receive, ident)
                assert not data(result)["deadlineExceeded"]
            if action != "eof":
                while True:
                    next_id = send("tools/call", batch)
                    reply, _ = receive()
                    assert reply["id"] == next_id, reply
                    if "result" in reply:
                        assert data(reply["result"])["items"][0]["matches"]
                        break
                    assert action == "cancel" and reply["error"]["code"] == -32001, reply
                    assert time.monotonic() - started < 3
                    time.sleep(0.01)
            assert time.monotonic() - started < 3


def check_navigation_costs(driver, root):
    with probe(driver, root, "read", 1) as ((send, receive, request), gate, _):
        def planned(op, **args):
            return dict(name="symbol_search", arguments=dict(operation=op, projectRoot=str(root), **args))

        def padded(cost):
            return dict(project_params(root), _meta={"padding": "x"*((cost-1)*65536)})

        first = send("tools/call", search(path="src/one.py"))
        await_path(gate / "entered")
        # Exactly 132 units. Hold the worker so no admission can expire during the test.
        specs = [planned("callers", file="src/one.py", target="one", scope="src"),
                 planned("outline", file="src/one.py"),
                 planned("metrics", file="src/one.py"),
                 planned("metrics", language="python", scope="src"),
                 dict(name="query_validate", arguments=dict(language="python", query="(_)", explain=True)),
                 planned("node_at", language="python", file="src/one.py", startByte=4),
                 planned("definitions", language="python", scope="src",
                         kinds=["class", "function", "method", "variable", "type", "import"]),
                 dict(name="query_validate", arguments=dict(language="python", query="(identifier)")),
                 search(paths=["src"])]
        assert 2 + 12 + 2 + 2 + (4+6) + 1 + 4 + 2 + 4 + 1 + 9*10 + 2 == 132
        queued = [send("tools/call", spec) for spec in specs + [padded(10)]*9 + [padded(2)]]
        overflow = send("tools/call", project_params(root))
        busy, _ = receive()
        assert busy["id"] == overflow and busy["error"]["code"] == -32001, busy
        cancel(send, queued[0])
        replacement = send("tools/call", specs[0])
        assert request("ping", {}) == {}
        for ident in [replacement, *queued[1:], first]:
            cancel(send, ident)
        (gate / "release").touch()
        success(request)


def check_output_boundary(driver, root):
    # Reserve the full tool budget without writing any of the worker replies.
    with probe(driver, root, "read", 1) as ((send, receive, request), gate, _):
        first = send("tools/call", search(path="src/one.py"))
        await_path(gate / "entered")
        queued = [send("tools/call", search(source="queued")) for _ in range(13)]
        overflow = send("tools/call", search(source="overflow"))
        busy, _ = receive()
        assert busy["id"] == overflow and busy["error"]["code"] == -32001, busy
        for ident in queued:
            cancel(send, ident)
        cancel(send, first)
        batch = send("tools/call", params([query("new")], paths=["src"]))
        assert request("ping", {}) == {}
        (gate / "release").touch()
        assert data(result_for(receive, batch)[0])["items"][0]["matches"]

    for overflow in (False, True):
        mode = "boundary-overflow" if overflow else "boundary-exact"
        with probe(driver, root, mode, 1, int(overflow)) as ((send, receive, _), gate, process):
            first = send("ping", {})
            await_path(gate / "entered")
            second = send("ping", {})
            if overflow:
                await_path(gate / "transport-failed")
            else:
                process.stdin.close()
                await_path(gate / "eof")
            (gate / "release").touch()
            for ident in ([first] if overflow else [first, second]):
                reply, size = receive()
                assert reply["id"] == ident and reply["result"] == {} and size == 8 * 1024 * 1024, reply


def check_blocked_writer(driver, root):
    # Hold the only worker and the writer independently. The event loop must
    # expire queued work and accept cancellation before either is released.
    with probe(driver, root, "blocked-writer", 1) as ((send, receive, request), gate, _):
        running = send("tools/call", search(source="running"))
        await_path(gate / "entered")
        catalogs = [send("tools/list", {}) for _ in range(96)]
        ready = send("ping", {}, ident="ready")
        await_path(gate / "other-entered")
        await_path(gate / "ready")
        queued = send("tools/call", search(source="queued", deadlineMs=100), ident="expired")
        await_path(gate / "queued")
        await_path(gate / "expired")
        cancel(send, queued)
        cancel(send, running)
        fence = send("ping", {}, ident="fence")
        await_path(gate / "fence")
        (gate / "release").touch()
        (gate / "other-release").touch()
        for ident in catalogs:
            assert result_for(receive, ident)[0]["tools"], ident
        assert result_for(receive, ready)[0] == {}
        deadline(result_for(receive, queued)[0])
        assert result_for(receive, fence)[0] == {}
        success(request)


def check_waiting_writer(driver, root):
    result = subprocess.run(
        [driver, "--workspace-root", root, "--workers", "4"], input=b"", capture_output=True, timeout=8,
        env=dict(os.environ, TREEMCP_TEST_GATE="reader-start-failure"))
    assert result.returncode == 1 and not result.stdout, result
    assert b"Cannot start MCP stdio: test reader start" in result.stderr, result


def check_publication(driver, root):
    batch = params([query("first"), query("second")], paths=["src"], maxResponseBytes=131072)
    with probe(driver, root, "control", 2) as ((_, _, request), _, __):
        expected = data(request("tools/call", batch))
    assert not expected["incomplete"] and all(item["matches"] for item in expected["items"])
    for spec in (search(path="src/one.py"), batch):
        for mode in ("publish-deadline", "publish-cancel"):
            with probe(driver, root, mode, 2) as ((send, receive, request), gate, _):
                expired = mode == "publish-deadline"
                ident = send("tools/call", dict(spec, arguments=dict(spec["arguments"], deadlineMs=350 if expired else 10000)))
                await_path(gate / "entered")
                if expired:
                    time.sleep(0.4)
                (gate / "release").touch()
                if expired:
                    result, size = result_for(receive, ident)
                    if spec == batch:
                        marked = partial(result)
                        assert marked["stats"] == expected["stats"] and size <= 131072
                        assert [i["matches"] for i in marked["items"]] == [i["matches"] for i in expected["items"]]
                    else:
                        deadline(result)
                success(request)


def check_late_batch(driver, root):
    write(root, "late/many.py", ("'" + "x" * 900 + "'\n") * 120)
    batch = params([query("first", "(string) @s", maxMatches=120), query("second")],
                   paths=["late"], deadlineMs=500, maxResponseBytes=1048576)
    for action in ("publish", "cancel", "eof"):
        with probe(driver, root, "late-batch", 1) as ((send, receive, request), gate, process):
            ident = send("tools/call", batch)
            await_path(gate / "entered")
            time.sleep(0.55)
            (gate / "release").touch()
            await_path(gate / "other-entered")
            # The worker holds the expired line. Control frames still reach the session.
            assert request("ping", {}) == {}
            next_id = send("tools/call", batch)
            busy, _ = receive()
            assert busy["id"] == next_id and busy["error"]["code"] == -32001, busy
            if action == "cancel":
                cancel(send, ident)
                assert request("ping", {}) == {}
            elif action == "eof":
                process.stdin.close()
                await_path(gate / "eof")
            (gate / "other-release").touch()
            if action != "cancel":
                result, size = result_for(receive, ident)
                marked = partial(result)
                assert len(marked["items"][0]["matches"]) == 120 and 131072 < size <= 1048576

    with probe(driver, root, "queued-final", 1) as ((send, receive, request), gate, _):
        ident = send("tools/call", batch)
        await_path(gate / "entered")
        blocker = send("tools/call", search(source="busy"), ident="block")
        await_path(gate / "other-entered")
        time.sleep(0.55)
        (gate / "release").touch()
        await_path(gate / "queued")
        cancel(send, ident)
        cancel(send, blocker)
        replacement = send("tools/call", params([query("new")], paths=["src"]))
        # The only worker is still blocked. A busy reply would precede this ping.
        assert request("ping", {}) == {}
        (gate / "other-release").touch()
        assert data(result_for(receive, replacement)[0])["items"][0]["matches"]


def check_filters(driver, executable, root):
    globs = dict(include=["src/**/*.py"] + [f"dir{i}/**/never.py" for i in range(63)],
                 exclude=[f"**/skip{i}.py" for i in range(64)])
    with probe(driver, root, "glob-count", 4) as ((_, _, request), _, __):
        for paths, filters in ((["src"], globs), (["src/one.py"], globs), (["src"], dict(include=[], exclude=[]))):
            spec = params([query("names")], paths=paths, **filters)
            actual = data(request("tools/call", spec))
            assert actual["items"][0]["matches"]
            cli = subprocess.run([executable, "--workspace-root", root, "call", "batch_search", "--args", "-"],
                                 input=json.dumps(spec["arguments"]).encode(), capture_output=True, timeout=10, check=True)
            assert not cli.stderr and json.loads(cli.stdout) == actual
    # Glob compilation must not occupy the protocol thread. Cancel between patterns.
    with probe(driver, root, "glob-stop", 1) as ((send, _, request), gate, _):
        occupied = send("tools/call", params([query("names")], paths=["src"], **globs))
        await_path(gate / "entered")
        assert request("ping", {}) == {}
        cancel(send, occupied)
        assert request("ping", {}) == {}
        (gate / "release").touch()
    for expired in (False, True):
        with probe(driver, root, "glob-stop", 1) as ((send, receive, request), gate, _):
            args = dict(operation="definitions", language="python", scope="src", projectRoot=str(root / "absent"),
                        dryRun=True, deadlineMs=350 if expired else 10000, **globs)
            ident = send("tools/call", dict(name="symbol_search", arguments=args))
            await_path(gate / "entered")
            assert request("ping", {}) == {}
            if expired:
                time.sleep(0.4)
            else:
                cancel(send, ident)
                assert request("ping", {}) == {}
            (gate / "release").touch()
            if expired:
                failure = data(result_for(receive, ident)[0])
                assert failure["status"] == "failed" and failure["limitsReached"] == ["deadlineMs"]
            success(request)
    # A busy batch takes precedence over detailed glob validation.
    with probe(driver, root, "compile", 4) as ((send, receive, _), gate, _):
        batch = params([query("names")], paths=["src"], **globs)
        occupied = send("tools/call", batch)
        await_path(gate / "entered")
        busy = send("tools/call", batch)
        reply, _ = receive()
        assert reply["id"] == busy and reply["error"]["code"] == -32001, reply
        invalid = params([query("names")], paths=["src"], include=["../invalid"])
        bad_id = send("tools/call", invalid)
        reply, _ = receive()
        assert reply["id"] == bad_id and reply["error"]["code"] == -32001, reply
        (gate / "release").touch()
        result, _ = result_for(receive, occupied)
        assert data(result)["items"][0]["matches"]
        result, _ = result_for(receive, send("tools/call", invalid))
        assert result["isError"] and "Invalid workspace glob" in result["content"][0]["text"]


def check_descriptor_budget(driver, root):
    if not sys.platform.startswith("linux"):
        return
    for name in ("first", "second"):
        write(root, name + "/d" * 62 + "/marker.py", name + "\n")
    for limit in (128, 42):
        prefix = ["prlimit", f"--nofile={limit}", "--"]
        with probe(driver, root, "read", 4, prefix=prefix) as ((send, receive, request), gate, child):
            fds = Path(f"/proc/{child.pid}/fd")
            baseline = len(list(fds.iterdir()))
            batch = send("tools/call", params([query("one")], paths=["first"]))
            await_path(gate / "entered")
            assert len(list(fds.iterdir())) <= baseline + 12
            other = search(paths=["second"])
            second = send("tools/call", other)
            reply, _ = receive()
            assert reply["id"] == second, reply
            if limit == 128:
                single = data(reply["result"])
                assert not single["incomplete"] and captures(single)[0][1] == "second"
            else:
                assert reply["error"]["code"] == -32001 and "descriptor" in reply["error"]["message"]
                assert request("ping", {}) == {}
            (gate / "release").touch()
            first = data(result_for(receive, batch)[0])
            assert not first["incomplete"] and captures(first["items"][0])[0][1] == "first"
            assert captures(data(request("tools/call", other)))[0][1] == "second"
            assert len(list(fds.iterdir())) <= baseline


def check_project_lifetime(driver, root):
    a, b = root / "A", root / "B"
    write(a, "worker.py", "marker_a\n")
    write(b, "worker.py", "marker_b\n")
    fill = [root / f"slot-{i}" for i in range(63)]
    for directory in fill:
        directory.mkdir()
    with probe(driver, root, "project-ready", 2) as ((send, receive, request), gate, _):
        pending = send("tools/call", project_params(a), ident="held-project")
        await_path(gate / "entered")
        b_id = checked_project(request, b)
        (gate / "release").touch()
        a_id = data(result_for(receive, pending)[0])["workspaceId"]
        for identifier, marker in ((b_id, "marker_b"), (a_id, "marker_a")):
            result = request("tools/call", search(path="worker.py", workspaceId=identifier))
            assert captures(data(result)) == [("worker.py", marker)]
    for path, expected in ((a, "match"), (root, "miss"), ("relative", "error"), (a, "unfinished")):
        with probe(driver, root, "project-ready", 1) as ((send, receive, _), gate, child):
            ident = "before-check" if expected == "unfinished" else "held-project"
            send("tools/call", project_params(path), ident=ident)
            await_path(gate / "entered")
            child.stdin.close()
            await_path(gate / "eof")
            (gate / "release").touch()
            if expected == "unfinished":
                continue  # wire_session also checks that there are no extra replies at EOF.
            result = result_for(receive, ident)[0]
            if expected == "match":
                payload = data(result)
                assert payload["matches"] is True and payload["workspaceId"], result
            elif expected == "miss":
                assert data(result) == {"matches": False}, result
            else:
                assert result["isError"] and "absolute projectRoot" in result["content"][0]["text"], result

    for action in ("cancel", "deadline", "registration-failure"):
        # The next project check must queue behind the gated worker. With a
        # second worker its replies could overtake the cancelled check.
        with probe(driver, root, "project-ready", 1) as ((send, receive, request), gate, child):
            for directory in fill:
                checked_project(request, directory)
            inspect = send("tools/call", project_params(a),
                           ident="register-oom" if action == "registration-failure" else "held-project")
            if action == "registration-failure":
                reply, _ = receive()
                assert reply["id"] == inspect and reply["error"]["code"] == -32603, reply
            else:
                await_path(gate / "entered")
            if action == "cancel":
                cancel(send, inspect)
            elif action == "deadline":
                time.sleep(5.1)  # The worker has opened the directory, but registration has a five-second budget.
            assert request("ping", {}) == {}
            (gate / "release").touch()
            if action == "deadline":
                deadline(result_for(receive, inspect)[0])
            identifier = checked_project(request, b)
            result = request("tools/call", search(path="worker.py", workspaceId=identifier))
            assert captures(data(result)) == [("worker.py", "marker_b")]
            for _ in range(8):
                denied = request("tools/call", project_params(a))
                assert denied["isError"] and "registry at capacity" in denied["content"][0]["text"], denied
            if os.name == "nt":
                moved = root / "unregistered"
                a.rename(moved)
                moved.rename(a)
            else:
                descriptors = Path(f"/proc/{child.pid}/fd")
                if descriptors.is_dir():
                    assert not any(entry.resolve() == a for entry in descriptors.iterdir())

    for same_project in (True, False):
        with probe(driver, root, "project-ready", 2) as ((send, receive, request), gate, _):
            for directory in fill:
                checked_project(request, directory)
            first = send("tools/call", project_params(a), ident="held-project")
            await_path(gate / "entered")
            second = checked_project(request, a if same_project else b)
            (gate / "release").touch()
            reply, _ = result_for(receive, first)
            if same_project:
                assert data(reply)["workspaceId"] == second, reply
            else:
                assert reply["isError"] and "registry at capacity" in reply["content"][0]["text"], reply

    if os.name == "posix":
        with probe(driver, root, "project-ready", 2) as ((send, receive, request), gate, _):
            queued = root / "queued"
            write(queued, "worker.py", "original\n")
            pending = send("tools/call", project_params(queued), ident="before-check")
            await_path(gate / "entered")
            old_id = checked_project(request, queued)
            queued.rename(root / "previous-queued")
            write(queued, "worker.py", "replacement\n")
            (gate / "release").touch()
            new_id = data(result_for(receive, pending)[0])["workspaceId"]
            assert old_id != new_id and checked_project(request, queued) == new_id
            check_invalid_workspace(request("tools/call", search(path="worker.py", workspaceId=old_id)))
            assert captures(data(request("tools/call", search(path="worker.py", workspaceId=new_id)))) == [
                ("worker.py", "replacement")]

        changing = root / "changing"
        write(changing, "worker.py", "original\n")
        with probe(driver, root, "project-ready", 2) as ((send, receive, request), gate, _):
            for directory in fill:
                checked_project(request, directory)
            old_id = checked_project(request, changing)
            pending = send("tools/call", project_params(changing), ident="held-project")
            await_path(gate / "entered")
            changing.rename(root / "previous")
            write(changing, "worker.py", "replacement\n")
            new_id = checked_project(request, changing)
            assert old_id != new_id
            (gate / "release").touch()
            assert result_for(receive, pending)[0]["isError"]
            assert checked_project(request, changing) == new_id
            check_invalid_workspace(request("tools/call", search(path="worker.py", workspaceId=old_id)))
            assert captures(data(request("tools/call", search(path="worker.py", workspaceId=new_id)))) == [
                ("worker.py", "replacement")]

    for workers in (1, 3):
        for batch in (False, True):
            with probe(driver, root, "project-read", workers) as ((send, receive, request), gate, _):
                a_id = checked_project(request, a)
                file = search(path="worker.py", workspaceId=a_id)
                a_call = params([query("a")], paths=["."], workspaceId=a_id) if batch else file
                pending = send("tools/call", a_call)
                await_path(gate / "entered")
                b_check = send("tools/call", project_params(b))
                if workers == 1:
                    assert request("ping", {}) == {}
                    cancel(send, pending)
                    (gate / "release").touch()
                b_id = data(result_for(receive, b_check)[0])["workspaceId"]
                result = request("tools/call", search(path="worker.py", workspaceId=b_id))
                assert captures(data(result)) == [("worker.py", "marker_b")]
                if workers > 1:
                    cancel(send, pending)
                    assert request("ping", {}) == {}
                    (gate / "release").touch()
                result = request("tools/call", file)
                assert captures(data(result)) == [("worker.py", "marker_a")]

    for batch in (False, True):
        with probe(driver, root, "project-read", 1) as ((send, receive, request), gate, _):
            identifier = checked_project(request, a)
            file = search(path="worker.py", workspaceId=identifier)
            pending = send("tools/call", params([query("a")], workspaceId=identifier) if batch else file)
            await_path(gate / "entered")
            assert data(request("tools/call", release_params(identifier))) == {"released": True}
            check_invalid_workspace(request("tools/call", file))
            (gate / "release").touch()
            reply = data(result_for(receive, pending)[0])
            assert captures(reply["items"][0] if batch else reply) == [("worker.py", "marker_a")]
            assert checked_project(request, a) != identifier

    for target, marker in ((a, "marker_a"), (b, "marker_b")):
        with probe(driver, root, "project-read", 2) as ((send, receive, request), gate, _):
            workspace_id = checked_project(request, target)
            spec = params([query("first"), query("second")], paths=["."], workspaceId=workspace_id, deadlineMs=300)
            pending = send("tools/call", spec)
            await_path(gate / "entered")
            time.sleep(0.35)
            (gate / "release").touch()
            payload = partial(result_for(receive, pending)[0])
            for item in payload["items"]:
                assert set(captures(item)) <= {("worker.py", marker)}, payload


if __name__ == "__main__":
    driver, executable = [Path(argument).resolve() for argument in sys.argv[1:]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "workspace"
        write(root, "src/one.py", "one\n#" + "x" * 2200 + "\n")
        check_stop(driver, root)
        check_failures(driver, root)
        check_owner_isolation(driver, root)
        check_eof(driver, root)
        check_queue_failure(driver, root)
        check_post_failure(driver, root)
        with probe(driver, root, "idle", 1) as ((_, _, request), _, __):
            time.sleep(0.3)
            assert request("ping", {}) == {}
        check_navigation_costs(driver, root)
        check_output_boundary(driver, root)
        check_blocked_writer(driver, root)
        check_waiting_writer(driver, root)
        check_publication(driver, root)
        check_late_batch(driver, root)
        check_filters(driver, executable, root)
        check_project_lifetime(driver, root)
        check_descriptor_budget(driver, root)

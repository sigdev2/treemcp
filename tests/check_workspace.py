"""Exercise the workspace boundary and freshness through one real stdio session."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading


if not __debug__:
    raise RuntimeError("These tests require Python assertions. Unset PYTHONOPTIMIZE and omit -O.")


@contextmanager
def wire_session(executable, root, *options, default_root=False, prefix=(), reply_sizes=None, process=None, env=None,
                 expected_status=0, cwd=None):
    command = [executable, *options] if default_root else [executable, "--workspace-root", root, *options]
    with subprocess.Popen(
        [*prefix, *command], cwd=cwd or (root if default_root else root.parent), env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as child:
        if process is not None:
            process(child)
        request_id = 0

        def send(method, params, notify=False, *, ident=None):
            nonlocal request_id
            frame = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notify:
                request_id += 1
                frame["id"] = request_id if ident is None else ident
            child.stdin.write((json.dumps(frame) + "\n").encode("utf-8"))
            child.stdin.flush()
            return frame.get("id")

        def receive():
            line = child.stdout.readline()
            assert line.endswith(b"\n") and not line.endswith(b"\r\n"), line[-100:]
            size = len(line)
            if reply_sizes is not None:
                reply_sizes.append(size)
            return json.loads(line), size

        def request(method, params):
            expected = send(method, params)
            reply, _ = receive()
            assert reply["id"] == expected, reply
            return reply["result"]

        try:
            request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                    "clientInfo": {"name": "workspace-test", "version": "1"}})
            send("notifications/initialized", {}, notify=True)
            yield send, receive, request
        finally:
            try:
                child.stdin.close()
            except BrokenPipeError:
                pass  # Collect the server's exit status and diagnostics below.
            try:
                status = child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                raise
            diagnostics = child.stderr.read()
            expected_diagnostics = b"MCP stdio operation failed.\n" if expected_status else b""
            assert status == expected_status and diagnostics.replace(b"\r\n", b"\n") == expected_diagnostics, (
                status, diagnostics)
            assert child.stdout.read() == b""


@contextmanager
def session(executable, root, *options):
    with wire_session(executable, root, *options) as (_, _, request):
        def call(name="structural_search", **args):
            if name != "batch_search":
                args.setdefault("language", "python")
            if name == "structural_search":
                args.setdefault("query", "(identifier) @name")
            result = request("tools/call", {"name": name, "arguments": args})
            if result.get("isError"):
                return result
            data = result["structuredContent"]
            assert data == json.loads(result["content"][0]["text"])
            return data

        yield call


def write(root, path, data):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return target


def span(source, expression, occurrence=0, *, last=None):
    """Locate literal UTF-8 boundaries without using any parser coordinates."""
    data = source.encode()
    token = expression.encode()
    start = -1
    for _ in range(occurrence + 1):
        start = data.index(token, start + 1)
    end = start + len(token) if last is None else data.index(last.encode(), start) + len(last.encode())
    result = {}
    for key, offset in (("start", start), ("end", end)):
        result[key + "Byte"] = offset
        result[key + "Row"] = data.count(b"\n", 0, offset)
        result[key + "Column"] = offset - data.rfind(b"\n", 0, offset) - 1
    return result


@contextmanager
def deny_read(path):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            assert kernel.CloseHandle(handle)
    else:
        path.chmod(0)
        try:
            yield
        finally:
            path.chmod(0o600)


def captures(result):
    return sorted((match["path"], match["captures"][0]["text"]) for match in result["matches"])


def project_params(path):
    return {"name": "check_workspace", "arguments": {"projectRoot": str(path)}}


def release_params(identifier):
    return {"name": "release_workspace", "arguments": {"workspaceId": identifier}}


def checked_project(request, path):
    result = request("tools/call", project_params(path))
    assert not result.get("isError"), (path, result)
    data = result["structuredContent"]
    assert data == json.loads(result["content"][0]["text"]) and data["matches"] is True, result
    assert isinstance(data["workspaceId"], str) and data["workspaceId"], result
    return data["workspaceId"]


def project_search(request, name, **args):
    result = request("tools/call", {"name": name, "arguments": args})
    assert not result.get("isError"), result
    return result["structuredContent"]


def check_invalid_workspace(result):
    assert result.get("isError") and result["_meta"]["treemcp/errorCode"] == "invalid_workspace_id", result


def check_windows_volume_root(executable, test_directory):
    with tempfile.TemporaryDirectory(dir=test_directory) as temporary:
        project = Path(temporary)
        root = Path(project.anchor)
        write(project, "worker.py", "volume_marker\n")
        with wire_session(executable, root, "--workspace-mode", "multi-project", "--ignore-dir", "ignored-test-name",
                          cwd=project) as (_, _, request):
            identifier = checked_project(request, project)
            payload = project_search(request, "structural_search", language="python", path="worker.py",
                                     query="(identifier) @name", workspaceId=identifier)
            assert captures(payload) == [("worker.py", "volume_marker")]
            assert request("tools/call", project_params(root))["structuredContent"] == {"matches": False}


def check_projects(executable, base):
    shared = base / "projects"
    a, b = shared / "A", shared / "team" / "Pr\u043eject B"
    plugin = b / "modules/plugin"
    cwd = b / "modules"
    query = {"language": "python", "query": "(function_definition name: (identifier) @name)"}
    write(a, "src/worker.py", "def alpha(): pass\n")
    write(a, "docs/worker.py", "def alpha_docs(): pass\n")
    write(a, "build/worker.py", "def excluded(): pass\n")
    expected = [("modules/docs/worker.py", "beta_docs"), ("modules/local.py", "beta_local"),
                ("modules/plugin-old/src/worker.py", "neighbor"),
                ("modules/plugin/src/worker.py", "plugin"), ("src/worker.py", "beta")]
    for path, name in expected:
        write(b, path, f"def {name}(): pass\n")
    write(shared, ".gitignore", "team/\n")
    write(b, ".gitignore", "/src/ignored.py\n")
    write(b, "modules/.ignore", "/hidden.py\n")
    for name in ("src/ignored.py", "modules/hidden.py", "generated/worker.py"):
        write(b, name, "def unwanted(): pass\n")
    (shared / "empty").mkdir()
    (shared / ".hidden").mkdir()
    write(shared, "file.py", "def ordinary_file(): pass\n")
    other = base / "projects-old" / "B"
    write(other, "src/worker.py", "def outside(): pass\n")
    junction_or_link(other, shared / "redirect")
    options = ("--add-ignore-dir", "generated", "--remove-ignore-dir", "docs")

    def search(request, paths, workspace_id=None, **kwargs):
        args = {**query, **kwargs, "paths": paths}
        if workspace_id is not None:
            args["workspaceId"] = workspace_id
        return project_search(request, "structural_search", **args)

    def check_without_project(request):
        assert project_search(request, "languages")["languages"]
        assert project_search(request, "query_validate", **query)["valid"]
        assert project_search(request, "syntax_tree", language="python", source="pass")["nodes"]
        assert project_search(request, "structural_search", **query, source="def inline(): pass\n")["matches"]

    def cli(root, name, args):
        reply = subprocess.run([executable, "--workspace-root", root, *options, "call", name, "--args", "-"],
                               cwd=cwd, input=json.dumps(args).encode(), capture_output=True, timeout=5, check=True)
        assert reply.stderr == b"", reply.stderr
        return json.loads(reply.stdout)

    def check_filters_and_limits(request, identifier):
        paths = [".", "modules"]
        filtered = search(request, paths, identifier, include=["/src/**"])
        assert captures(filtered) == [expected[-1]]
        assert filtered == cli(b, "structural_search", dict(query, paths=paths, include=["/src/**"]))
        fixture = write(b, "src/limits.py", "def first(): pass\ndef second(): pass\n")
        limited = search(request, ["src/limits.py"], identifier, maxMatches=1)
        assert limited == cli(b, "structural_search", dict(query, paths=["src/limits.py"], maxMatches=1))
        assert limited["truncated"] and captures(limited) == [("src/limits.py", "first")], limited
        fixture.unlink()

    if os.name == "posix":
        startup = base / "startup"
        write(startup, "worker.py", "def original(): pass\n")
        with wire_session(executable, startup) as (_, _, request):
            identifier = checked_project(request, startup)
            startup.rename(base / "renamed-startup")
            write(startup, "worker.py", "def replacement(): pass\n")
            legacy = {"name": "structural_search", "arguments": dict(query, path="worker.py")}
            assert captures(request("tools/call", legacy)["structuredContent"]) == [("worker.py", "original")]
            legacy["arguments"]["workspaceId"] = identifier
            check_invalid_workspace(request("tools/call", legacy))
            assert request("tools/call", project_params(startup))["isError"]

        # The operator's path is resolved by the kernel, including a parent after a link.
        physical = base / "physical-project"
        write(physical, "worker.py", "def physical_marker(): pass\n")
        (physical / "subdir").mkdir()
        link = base / "project-link"
        link.symlink_to(physical / "subdir")
        configured = link / ".."
        assert captures(cli(configured, "structural_search", dict(query, path="worker.py"))) == [
            ("worker.py", "physical_marker")]
        with wire_session(executable, configured, cwd=base) as (_, _, request):
            identifier = checked_project(request, physical)
            assert request("tools/call", project_params(base))["structuredContent"] == {"matches": False}
            assert captures(search(request, ["worker.py"], identifier)) == [("worker.py", "physical_marker")]
            link.unlink()
            link.symlink_to(a)
            check_invalid_workspace(request("tools/call", {"name": "structural_search", "arguments":
                                    dict(query, paths=["."], workspaceId=identifier)}))

    # A replacement must also lift defaults during project selection and in the selected workspace.
    replacement = ("--workspace-mode", "multi-project", "--ignore-dir", "generated")
    with wire_session(executable, shared, *replacement) as (_, _, request):
        checked_project(request, a / "build")
        assert request("tools/call", project_params(b / "generated"))["isError"]
        assert captures(search(request, ["."], checked_project(request, b))) == expected

    choices = [(["."], expected), (["modules"], expected[:-1]), ([".", "modules"], expected)]
    cli_results = {}
    mode = (*options, "--workspace-mode", "multi-project")
    # Exercise the fallback in order, with the shell one level below the editor root.
    with wire_session(executable, a, *options, cwd=cwd) as (_, _, request):
        assert request("tools/call", project_params(b))["structuredContent"] == {"matches": False}
        for paths, wanted in choices:
            result = cli(b, "structural_search", dict(query, paths=paths))
            assert captures(result) == wanted
            cli_results[tuple(paths)] = result
        bad = request("tools/call", {"name": "structural_search", "arguments": dict(query, path="src/worker.py",
                                                                                 workspaceId="foreign")})
        check_invalid_workspace(bad)
    for root, flags in ((b, options), (shared, mode)):
        with wire_session(executable, root, *flags, cwd=cwd) as (_, _, request):
            check_without_project(request)
            identifier = checked_project(request, b)
            for tool, args in (("syntax_tree", dict(language="python")), ("structural_search", query)):
                inline = dict(args, workspaceId=identifier, source="def inline(): pass\n")
                error = request("tools/call", dict(name=tool, arguments=inline))
                assert error["isError"] and "workspaceId is only valid with path or paths" in error["content"][0]["text"]
            for control in (dict(name="languages", arguments={}), project_params(b), release_params(identifier)):
                control["arguments"]["deadlineMs"] = 1000
                result = request("tools/call", control)
                assert result["isError"] and "deadlineMs" in result["content"][0]["text"], result
            for paths, _ in choices:
                assert search(request, paths, identifier) == cli_results[tuple(paths)]

    cwd = plugin / "src"
    for paths, _ in choices:
        assert cli(b, "structural_search", dict(query, paths=paths)) == cli_results[tuple(paths)]
    batch = {"paths": [".", "modules"], "queries": [
        dict(query, id="functions"), dict(query, id="modules", query="(module) @module")]}
    partial = dict(batch, paths=["src", "missing"])
    batches = [(args, cli(b, "batch_search", args)) for args in (batch, partial)]
    for match in cli_results[(".",)]["matches"]:
        capture, = match["captures"]
        assert capture["range"] == {"startByte": 4, "endByte": 4 + len(capture["text"]),
                                    "startRow": 0, "endRow": 0, "startColumn": 4,
                                    "endColumn": 4 + len(capture["text"])}, capture
    with wire_session(executable, b, *options, "--workspace-mode", "project", cwd=cwd) as (_, _, request):
        b_id = checked_project(request, b)
        assert request("tools/call", project_params(plugin))["structuredContent"] == {"matches": False}
        assert captures(cli(plugin, "structural_search", dict(query, paths=["."]))) == [("src/worker.py", "plugin")]
        for paths, wanted in choices:
            assert captures(search(request, paths)) == wanted
            assert search(request, paths, b_id) == cli_results[tuple(paths)]
        for args, wanted in batches:
            assert project_search(request, "batch_search", **args, workspaceId=b_id) == wanted
        check_filters_and_limits(request, b_id)

    with wire_session(executable, shared, *mode, cwd=cwd) as (_, _, request):
        a_id = checked_project(request, a)
        b_id = checked_project(request, b)
        assert checked_project(request, str(b) + os.sep) == b_id
        if os.name == "nt":
            assert checked_project(request, b.as_posix()[0].swapcase() + b.as_posix()[1:]) == b_id
        plugin_id = checked_project(request, plugin)
        assert len({a_id, b_id, plugin_id}) == 3
        a_result = search(request, ["."], a_id)
        assert captures(a_result) == [("docs/worker.py", "alpha_docs"), ("src/worker.py", "alpha")], a_result
        assert a_result == cli(a, "structural_search", dict(query, paths=["."]))
        docs_id = checked_project(request, a / "docs")
        assert captures(search(request, ["."], docs_id)) == [("worker.py", "alpha_docs")]
        assert captures(search(request, ["."], plugin_id)) == [("src/worker.py", "plugin")]
        for paths, wanted in choices:
            result = search(request, paths, b_id)
            assert captures(result) == wanted and result == cli_results[tuple(paths)], result
        check_filters_and_limits(request, b_id)
        tree = project_search(request, "syntax_tree", language="python", path="src/worker.py",
                              maxDepth=0, workspaceId=b_id)
        assert tree["nodes"][0]["range"]["endByte"] == len("def beta(): pass\n"), tree
        single = project_search(request, "structural_search", **query, path="src/worker.py", workspaceId=b_id)
        assert captures(single) == [expected[-1]], single
        for args, wanted in batches:
            assert project_search(request, "batch_search", **args, workspaceId=b_id) == wanted
        payload = batches[0][1]
        assert [item["id"] for item in payload["items"]] == ["functions", "modules"]
        assert captures(payload["items"][0]) == expected
        payload = batches[1][1]
        assert [entry["path"] for entry in payload["diagnostics"]] == ["missing"], payload
        assert request("tools/call", {"name": "structural_search", "arguments": dict(query, paths=["."])})["isError"]
        for path in (shared, other, other / "absent", shared / "missing", shared / "file.py"):
            assert request("tools/call", project_params(path))["structuredContent"] == {"matches": False}, path
        for path in (shared / "redirect", shared / ".hidden", a / "build", b / "generated"):
            assert request("tools/call", project_params(path))["isError"], path
        if os.name == "posix" and os.pathconf(shared, "PC_NAME_MAX") == 255:
            too_long = shared / ("\u00e9" * 128)
            failure = request("tools/call", project_params(too_long))
            assert failure["isError"] and "limit" in failure["content"][0]["text"], failure
        for args in ({}, {"projectRoot": None}, {"projectRoot": 2}, {"projectRoot": ""}, {"projectRoot": "relative"},
                     {"projectRoot": str(b) + "/../A"}, {"projectRoot": str(b) + "\0"}):
            assert request("tools/call", {"name": "check_workspace", "arguments": args})["isError"], args
        if os.name == "nt":
            for path in (r"G:folder", r"\folder", r"\\?\G:\folder", r"\\.\NUL", r"\\host", r"\\host\share\..\B"):
                assert request("tools/call", project_params(path))["isError"], path
            for path in (r"\\unreachable-test-host\share\B", r"\\unreachable-test-host\other\B",
                         ("Z" if shared.drive.upper() != "Z:" else "Y") + ":/projects/B"):
                assert request("tools/call", project_params(path))["structuredContent"] == {"matches": False}, path
        outside = str(shared) + "-off/" + "/".join(["\u00e9" * 100] * 19) + "/"
        for length in (4095, 4096, 4097):
            path = outside + "x" * (length - len(outside.encode()))
            result = request("tools/call", project_params(path))
            if length <= 4096:
                assert result["structuredContent"] == {"matches": False}, result
            else:
                assert result["isError"], result
        deepest = shared / ("d/" * 65)
        deepest.mkdir(parents=True)
        for depth, directory in ((63, deepest.parent.parent), (64, deepest.parent)):
            write(directory, "worker.py", f"def level_{depth}(): pass\n")
            identifier = checked_project(request, directory)
            result = search(request, ["worker.py"], identifier)
            assert captures(result) == [("worker.py", f"level_{depth}")], result
        result = request("tools/call", project_params(deepest))
        assert result["isError"] and "depth" in result["content"][0]["text"], result
        empty = shared / "empty"
        empty_id = checked_project(request, empty)
        first = search(request, ["."], empty_id)
        assert not first["matches"] and not first["incomplete"], first
        write(empty, "new.py", "def added(): pass\n")
        assert checked_project(request, empty) == empty_id
        assert captures(search(request, ["."], empty_id)) == [("new.py", "added")]
        if os.name == "posix" and os.geteuid() != 0:
            denied = shared / "denied"
            denied.mkdir()
            denied.chmod(0)
            try:
                assert request("tools/call", project_params(denied))["isError"]
            finally:
                denied.chmod(0o700)
        for names in (("CaseCheck", "casecheck"), ("\u00e9", "e\u0301")):
            first, second = (shared / name for name in names)
            first.mkdir()
            try:
                second.mkdir()
            except FileExistsError:
                print("Project spelling variants share one directory on this volume:", names)
                continue
            write(first, "worker.py", "def first_name(): pass\n")
            write(second, "worker.py", "def second_name(): pass\n")
            first_id, second_id = (checked_project(request, directory) for directory in (first, second))
            assert first_id != second_id
            assert captures(search(request, ["."], first_id)) == [("worker.py", "first_name")]
            assert captures(search(request, ["."], second_id)) == [("worker.py", "second_name")]
        held = shared / "held"
        try:
            b.rename(held)
        except PermissionError:
            assert os.name == "nt" and captures(search(request, ["src"], b_id)) == [expected[-1]]
        else:
            write(b, "src/worker.py", "def replacement(): pass\n")
            args = dict(query, path="src/worker.py", workspaceId=b_id)
            check_invalid_workspace(request("tools/call", {"name": "structural_search", "arguments": args}))
            new_id = checked_project(request, b)
            assert new_id != b_id and captures(search(request, ["."], new_id)) == [("src/worker.py", "replacement")]
    if os.name == "nt" and not held.exists():
        b.rename(held)
        held.rename(b)
    if os.name == "nt":
        nested = shared / "ancestor" / "nested"
        write(nested, "worker.py", "def pinned_marker(): pass\n")
        for ancestor in (nested.parent, shared):
            moved = ancestor.with_name(ancestor.name + "-moved")
            with wire_session(executable, shared, *mode, cwd=base) as (_, _, request):
                identifier = checked_project(request, nested)
                try:
                    ancestor.rename(moved)
                except PermissionError:
                    assert captures(search(request, ["."], identifier)) == [("worker.py", "pinned_marker")]
                else:
                    check_invalid_workspace(request("tools/call", {"name": "structural_search", "arguments":
                                            dict(query, paths=["."], workspaceId=identifier)}))
            if not moved.exists():
                ancestor.rename(moved)
            moved.rename(ancestor)
    with wire_session(executable, shared, *mode) as (_, _, request):
        args = dict(query, paths=["."], workspaceId=b_id)
        check_invalid_workspace(request("tools/call", {"name": "structural_search", "arguments": args}))
        assert checked_project(request, b) != b_id
    if os.name == "posix":
        intermediate = shared / "intermediate"
        nested = intermediate / "nested"
        write(nested, "worker.py", "def preserved(): pass\n")
        with wire_session(executable, shared, *mode) as (_, _, request):
            identity = checked_project(request, nested)
            intermediate.rename(shared / "previous")
            intermediate.mkdir()
            (shared / "previous/nested").rename(nested)
            file_call = {"name": "structural_search", "arguments": dict(query, paths=["."], workspaceId=identity)}
            check_invalid_workspace(request("tools/call", file_call))
            identity = checked_project(request, nested)
            shared.rename(base / "old-root")
            write(nested, "worker.py", "def wrong_root(): pass\n")
            file_call["arguments"]["workspaceId"] = identity
            check_invalid_workspace(request("tools/call", file_call))
            assert request("tools/call", project_params(nested))["isError"]
        with wire_session(executable, Path(base.anchor), *mode) as (_, _, request):
            identity = checked_project(request, nested)
            assert captures(search(request, ["."], identity)) == [("worker.py", "wrong_root")]
            assert request("tools/call", project_params(Path(base.anchor)))["structuredContent"] == {"matches": False}


def check_unicode_names(call, root):
    write(root, "unicode/n.py", "plain\n")
    write(root, "unicode/\ufeffn.py", "prefixed\n")
    found = call(paths=["unicode"])
    assert not found["incomplete"], found
    for path, name in (("unicode/n.py", "plain"), ("unicode/\ufeffn.py", "prefixed")):
        assert captures(call(path=path)) == [(path, name)]
    assert captures(found) == [("unicode/n.py", "plain"), ("unicode/\ufeffn.py", "prefixed")], found


def junction_or_link(target, link):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def check_inputs(call, root):
    for prefix, expected in [(78, "a" * 78 + "\U0001f600"), (79, "a" * 79)]:
        result = call(source="x", **{"a" * prefix + "\U0001f600" + "x": True})
        assert result["isError"] and result["content"][0]["text"] == "Unknown argument: " + expected, result
    for path in ("", ".", "..", "src/../a.py", "src/./a.py", "src//a.py", "src/", "/a.py",
                 str(root / "a.py"), "C:relative", "a.py:stream", r"\\.\NUL", r"\\host\share",
                 "aux.txt", "COM\u00b9.py", "lpt\u00b2.py", "  cOnIn$ .py", "conout$.txt", "PrN", "NuL.x.y",
                 "a\x00b", "trailing.", "src\\a.py", *(f"bad{ch}.py" for ch in '"*?<>|')):
        result = call("syntax_tree", path=path)
        message = "Expected a relative workspace path" if path else "path is outside its UTF-8 byte limit"
        assert result.get("isError") and result["content"][0]["text"] == message, (path, result)
        if path != ".":
            assert call(paths=["a.py", path]).get("isError"), repr(path)
    for bad in ({}, {"source": "", "path": "a.py"}, {"paths": []}, {"paths": ["a.py", 4]},
                {"paths": ["."], "include": ["../*"]}, {"path": "a.py", "exclude": []}):
        assert call(**bad).get("isError"), bad


def check_freshness(call, root):
    query = {"paths": [".", "src", "src/a.py", "src"], "include": ["src/**/*.py"]}
    path = write(root, "src/a.py", "# \u03c0\r\nold = 1\n")
    first = call(**query)
    assert captures(first) == [("src/a.py", "old")], first
    assert first["matches"][0]["captures"][0]["range"]["startByte"] == 6
    assert not first["incomplete"] and not first["truncated"]
    write(root, "src/a.py", "new = 1\n")
    assert captures(call(path="src/a.py")) == [("src/a.py", "new")]
    write(root, "replace.py", "replacement = 1\n").replace(path)
    assert captures(call(**query)) == [("src/a.py", "replacement")]
    tree = call("syntax_tree", path="src/a.py", maxDepth=0)
    assert tree["nodes"][0]["range"]["endByte"] == path.stat().st_size
    path.unlink()
    deleted = call(**query)
    assert captures(deleted) == [] and not deleted["incomplete"], deleted
    assert call(path="src/a.py").get("isError")
    missing = call(paths=["src/a.py"])
    assert missing["incomplete"] and missing["diagnostics"]


def check_scope_boundaries(executable, root):
    write(root, "by_type/sample.txt", "value")
    write(root, "by_type/uppercase.PY", "uppercase")
    # A component at depth 64 is eligible. One more component exceeds the traversal bound.
    parent = "d/" * 63
    edge = parent + "edge.py"
    deep = parent + "d/deep.py"
    for path in [edge, deep, "top.py", "sub/top.py", "sub/nested/top.py"]:
        write(root, path, "value")
    # Excluded entries beyond the depth limit must not add diagnostics.
    junction_or_link(root / "sub", (root / deep).parent / "link")
    write(root, parent + "d/wrong.txt", "other")
    write(root, parent + "d/.ignore", "ignored.py\n")
    write(root, parent + "d/ignored.py", "ignored")
    with wire_session(executable, root, default_root=True) as (_, _, request):
        languages = project_search(request, "languages")["languages"]
        reply = request("tools/call", dict(name="structural_search", arguments=dict(
            path="top.py", language="python", query="(identifier) @name")))
        assert captures(reply["structuredContent"]) == [("top.py", "value")], reply
    # protocol.stdio independently pins the catalog. Exercise every advertised
    # extension together so a grammar selecting a neighbour's files also fails.
    sources = {"cpp": "int value;", "c": "int value;", "python": "value = 1", "rust": "fn value() {}",
               "go": "package p\nfunc value() {}\n", "java": "class value {}",
               "ruby": "def value; end", "kotlin": "fun value() {}", "swift": "func value() {}",
               "php": "<?php function value() {}", "haskell": "value = 1\n", "zig": "fn value() void {}",
               "csharp": "class value {}",
               **{lang: "const value = 1;" for lang in ("javascript", "typescript", "tsx")}}
    expected_by_language = {}
    for language in languages:
        lang = language["id"]
        expected = []
        for ext in language["extensions"]:
            # .C and .c need distinct stems on case-insensitive filesystems.
            path = "by_type/lower.c" if ext == ".c" else "by_type/sample" + ext
            write(root, path, sources[lang])
            expected.append((path, "value"))
        expected_by_language[lang] = sorted(expected)
    with session(executable, root) as call:
        if os.name == "posix":
            for path in ("NUL.py", "a:b.py", "module /item.py"):
                write(root, "portable/" + path, "skip")
                assert call(path="portable/" + path)["isError"]
            write(root, "portable/ok.py", "keep")
            item = dict(id="py", language="python", query="(identifier) @name")

            def check_names(directory, partial):
                single = call(paths=[directory])
                batch = call("batch_search", paths=[directory], queries=[item])
                for data in (single, batch):
                    assert data["incomplete"] == partial, data
                    assert [d["path"] for d in data["diagnostics"]] == ([directory] if partial else []), data
                for data in (single, batch["items"][0]):
                    assert data["incomplete"] == partial and captures(data) == [(directory + "/ok.py", "keep")], data

            check_names("portable", True)
            write(root, "bytes/ok.py", "keep")
            for raw, partial in ((b".hidden\xff.py", False), (b"bad\xff.py", True)):
                with open(os.path.join(os.fsencode(root / "bytes"), raw), "wb") as stream:
                    stream.write(b"skip")
                check_names("bytes", partial)
        identifiers = {"php": "name", "haskell": "variable", "swift": "simple_identifier"}
        queries = [dict(id=lang, language=lang, query=f"({identifiers.get(lang, 'identifier')}) @name")
                   for lang in expected_by_language]
        batch = call("batch_search", paths=["by_type"], queries=queries)
        assert [item["id"] for item in batch["items"]] == list(expected_by_language)
        assert not batch["incomplete"] and not batch["truncated"] and not batch["diagnostics"]
        builds = sum(map(len, expected_by_language.values()))
        assert batch["stats"]["treeBuilds"] == builds and batch["stats"]["filesRead"] == builds - 1  # shared .h
        for item, query in zip(batch["items"], queries, strict=True):
            lang = item["id"]
            for data in (item, call(language=lang, query=query["query"], paths=["by_type"])):
                assert not data["hasSyntaxErrors"] and not data["incomplete"] and not data["truncated"], data
                assert captures(data) == expected_by_language[lang], (lang, data)
        assert captures(call(path="by_type/sample.txt")) == [("by_type/sample.txt", "value")]
        for glob, paths in [("/top.py", ["top.py"]), ("sub/**", ["sub/nested/top.py", "sub/top.py"])]:
            assert captures(call(paths=["top.py", "sub"], include=[glob])) == [(p, "value") for p in paths]
        python_query = dict(id="py", language="python", query="(identifier) @name")
        for name, args in [("structural_search", {}), ("batch_search", {"queries": [python_query]})]:
            for patterns in (["sub/"], ["**/sub/"], ["*.py", "sub/"]):
                error = call(name, paths=["sub"], include=patterns, **args)
                assert error["isError"] and "src/**" in error["content"][0]["text"], error
            for filters, files in [({"include": ["sub/**"]}, ["sub/nested/top.py", "sub/top.py"]),
                                   ({"exclude": ["sub/"]}, ["top.py"])]:
                result = call(name, paths=["sub", "top.py"], **filters, **args)
                item = result["items"][0] if name == "batch_search" else result
                assert not item["incomplete"] and [p for p, _ in captures(item)] == files, result
        for name in ["é.py", "😀.py", "ab.py", "a.py", "d.py"]:
            write(root, "unicode/" + name, "value")
        for glob, names in [("?.py", ["a.py", "d.py", "é.py", "😀.py"]),
                            ("[a-c].py", ["a.py"]), ("[!a-c].py", ["d.py", "é.py", "😀.py"])]:
            assert captures(call(paths=["unicode"], include=[glob])) == [("unicode/" + n, "value") for n in names]
        for glob in ["[", "a\\b", "a\x00b"]:
            error = call(paths=["sub"], include=[glob])
            assert error["isError"] and error["content"][0]["text"] == "Invalid workspace glob", error
        repeated = "stars/" + "a" * 102 + "bcccc.py"
        write(root, repeated, "value")
        for glob, match in [("*a" * 5 + "b?.py", False), ("*a" * 5 + "*b????.py", True),
                            ("*[a*]**a*b[!d]???.py", True)]:
            for option in ("include", "exclude"):
                data = call(paths=["stars"], **{option: [glob]})
                assert not data["incomplete"], data
                assert captures(data) == ([(repeated, "value")] if match == (option == "include") else [])
        assert captures(call(path=edge)) == [(edge, "value")]
        invalid = call(paths=[deep])
        assert invalid["isError"] and invalid["content"][0]["text"] == "Expected a relative workspace path", invalid
        partial = call(paths=["d"])
        assert partial["incomplete"] and captures(partial) == [(edge, "value")], partial
        assert partial["diagnostics"] == [dict(path=deep, message="Workspace path limit exceeded")], partial
        for tool, extra in (("structural_search", {}), ("batch_search", {"queries": [python_query]})):
            filtered = call(tool, paths=["d"], exclude=["deep.py"], **extra)
            assert not filtered["diagnostics"] and not filtered["incomplete"], filtered

        # 255 UTF-16 units precede the supplementary character in each missing path.
        folder = "a" * 64
        (root / folder).mkdir()
        prefix = folder + "/" + "b" * 190
        missing = prefix + "\U0001f600.py"
        paths = [missing] + [f"missing{i:02}.py" for i in range(20)]
        q = dict(id="names", language="python", query="(identifier) @n")
        for result in [call(paths=paths), call("batch_search", paths=paths, queries=[q])]:
            assert result["incomplete"] and not result["truncated"], result
            diagnostics = result["diagnostics"]
            assert len(diagnostics) == 16 and all(d["message"] == "Workspace path not found" for d in diagnostics)
            reported = [d["path"] for d in diagnostics]
            assert len(set(reported)) == 16 and set(reported) <= {prefix, *paths[1:]}, reported
        for result in [call(paths=[missing]), call("batch_search", paths=[missing], queries=[q])]:
            assert result["diagnostics"] == [dict(path=prefix, message="Workspace path not found")], result


def check_text_content(executable, root):
    source = 's = "a\x1bb"\r\n'
    write(root, ".gitignore", "# control \x1b\r\nignored.py\r\n")
    write(root, "ignored.py", "ignored")
    write(root, "sample.py", source)
    write(root, "with-nul.py", b"hidden\x00name")
    write(root, "invalid.py", b"hidden\xffname")
    with session(executable, root) as call:
        query = dict(id="names", language="python", query="(identifier) @name")
        inline = call(source=source)
        direct = call(path="sample.py")
        selected = call(paths=["sample.py"])
        scoped = call(paths=["."])
        batch = call("batch_search", paths=["."], queries=[query])
        assert batch["stats"]["filesRead"] == 3 and batch["stats"]["filesParsed"] == 1, batch
        assert not batch["diagnostics"] and not batch["incomplete"], batch
        for result in (inline, direct, selected, scoped, batch["items"][0]):
            assert not result["incomplete"] and not result["truncated"] and not result["hasSyntaxErrors"], result
            match, = result["matches"]
            assert match["captures"] == inline["matches"][0]["captures"]
            assert match["captures"][0]["text"] == "s"
        for path in ("with-nul.py", "invalid.py", "ignored.py"):
            assert call(path=path).get("isError"), path


def check_filters(call, root, outside):
    write(root, ".gitignore", "# root\n/blocked/\nskip*.py\n!skip_keep.py\n")
    write(root, "src/.gitignore", "/local.py\nreinclude/**\n!reinclude/ok.py\n")
    for name in ("blocked/inside.py", "src/local.py", "src/reinclude/bad.py", "src/reinclude/ok.py",
                 "src/sub/local.py", "src/skip_this.py", "src/skip_keep.py", ".hidden.py", ".git/hidden.py",
                 "src/vendor/filtered.py", "wrong.cpp", "test.py"):
        write(root, name, "identifier\n")
    for name, data in (("with-nul.py", b"a\x00b"), ("invalid.py", b"\xff")):
        write(root, name, data)
    write(outside, "outside.py", "secret\n")
    junction_or_link(outside, root / "link")
    if os.name == "nt":
        import ctypes
        hidden = write(root, "win_hidden.py", "secret\n")
        assert ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 2)
        assert call(path="win_hidden.py").get("isError")
        with (root / "test.py").open("ab"):
            assert call(path="test.py").get("isError")
            result = call(paths=["."], include=["src/sub/local.py"])
            assert not result["incomplete"] and captures(result) == [("src/sub/local.py", "identifier")], result
        print("Windows: hidden attribute and write-sharing conflict exercised")
    else:
        (root / "filelink.py").symlink_to(outside / "outside.py")
        os.mkfifo(root / "fifo.py")
        with socket.socket(socket.AF_UNIX) as local:
            local.bind(str(root / "socket.py"))
            assert call(path="socket.py").get("isError")
        assert call(path="fifo.py").get("isError")
        print("POSIX: FIFO and Unix socket rejected")
    assert call(path="link/outside.py").get("isError")
    assert call(path="../outside/outside.py").get("isError")
    for path in ("src/reinclude/bad.py", "blocked/inside.py", ".hidden.py", "src/local.py", "with-nul.py"):
        assert call(path=path).get("isError"), path
    expected = ["src/reinclude/ok.py", "src/skip_keep.py", "src/sub/local.py", "test.py"]
    scope = {"paths": [".", "src", "src/skip_keep.py"], "include": ["**/*.p[y]"], "exclude": ["**/vendor/"]}
    result = call(**scope)
    assert [p for p, _ in captures(result)] == expected and not result["incomplete"], result
    # An exact selector and a directory listing must agree on globs and nested ignore rules.
    for path in ("src/reinclude/ok.py", "src/reinclude/bad.py", "src/vendor/filtered.py", "src/local.py"):
        direct = call(**dict(scope, paths=[path]))
        assert not direct["incomplete"] and captures(direct) == [hit for hit in captures(result) if hit[0] == path]
    limited = call(**scope, maxMatches=1)
    assert len(limited["matches"]) == 1 and limited["truncated"]
    write(root, "src/.gitignore", "*.py\n")
    assert [p for p, _ in captures(call(**scope))] == ["test.py"]
    ignore = write(root, ".ignore", "/test.py\n")
    filtered = call(**scope)
    assert not filtered["incomplete"] and captures(filtered) == [], filtered
    ignore.unlink()
    write(root, "src/.gitignore", b"\xff")
    partial = call(**scope)
    assert partial["incomplete"] and partial["diagnostics"][0]["path"] == "src"
    assert [p for p, _ in captures(partial)] == ["test.py"]
    too_big = write(root, "large.py", b"")
    with too_big.open("wb") as output:
        output.truncate(8 * 1024 * 1024 + 1)
    assert call(path="large.py").get("isError")
    partial = call(paths=["large.py", "test.py"])
    assert partial["incomplete"] and partial["diagnostics"] and len(partial["matches"]) == 1


def check_search_exclusions(executable, root):
    defaults = ["docs", "nested/docs", "src/cmake", "build", "src/deep/CMakeFiles", "dist", "src/coverage",
                "src/__pycache__"]
    custom = ["generated", "src/deep/cache.py"]
    always_visible = ["build_tools/example.py", "src/Docs/example.py", "src/generated_tools/example.py",
                      "cache.py", "src/keep.py", "nested/skip.py"]
    for directory in defaults + custom:
        write(root, directory + "/a.py", "found")
    for path in always_visible + [".hidden/example.py", "src/.hidden.py", "src/ignored.py", "src/request.py",
                                  "src/skip.py", "src/artifacts/example.py"]:
        write(root, path, "found")
    write(root, ".ignore", "artifacts/\n")
    write(root, "src/artifacts/.gitignore", b"\xff")
    write(root, "src/.gitignore", "/ignored.py\n/keep.py\n")
    local_ignore = write(root, "src/.ignore", "/skip.py\n!keep.py\n")
    if os.name == "nt":
        import ctypes
        assert ctypes.windll.kernel32.SetFileAttributesW(str(local_ignore), 2)

    query = {"id": "names", "language": "python", "query": "(identifier) @name"}
    for options, skipped, visible in [
        ([], defaults, custom),
        (["--ignore-dir", "generated", "--ignore-dir", "cache.py"], custom, defaults),
    ]:
        # Entering this subtree would read the invalid ignore file and mark the search incomplete.
        invalid = write(root, skipped[-1] + "/.gitignore", b"\xff")
        with session(executable, root, *options) as call:
            expected = sorted(always_visible + [directory + "/a.py" for directory in visible])
            for paths, wanted in [(["."], expected), ([skipped[0]], []), ([skipped[0] + "/a.py"], []),
                                  ([skipped[-1] + "/a.py"], []),
                                  (["src/skip.py", "src/artifacts/example.py"], [])]:
                scope = {"paths": paths, "exclude": ["request.py"]}
                single = call(**scope)
                batch = call("batch_search", queries=[query], **scope)
                for response in (single, batch):
                    assert not response["diagnostics"] and not response["incomplete"] and not response["truncated"], response
                for result in [single, batch["items"][0]]:
                    assert [path for path, _ in captures(result)] == wanted, result
                assert batch["stats"]["filesVisited"] == len(wanted), batch
            path = skipped[0] + "/a.py"
            assert captures(call(path=path)) == [(path, "found")]
            assert call(path="src/skip.py").get("isError")
            assert call(path="src/artifacts/example.py").get("isError")
        invalid.unlink()

    with session(executable, root, "--remove-ignore-dir", "docs") as call:
        for selector, wanted in (("docs", ["docs/a.py"]), ("docs/a.py", ["docs/a.py"]),
                                 ("nested/docs", ["nested/docs/a.py"]), ("build", [])):
            result = call(paths=[selector])
            assert not result["diagnostics"] and not result["incomplete"] and not result["truncated"], result
            assert captures(result) == [(path, "found") for path in wanted], result


def check_explicit_access(call, root):
    if os.name == "nt":
        wrong_case = write(root, "case/.Ignore", "*.py\n")
        write(root, "case/.GITIGNORE", "*.py\n")
        write(root, "case/test.py", "visible")
        result = call(paths=["case"])
        assert not result["incomplete"] and not result["diagnostics"], result
        assert captures(result) == [("case/test.py", "visible")]
        assert captures(call(path="case/test.py")) == captures(result)
        with wrong_case.open("ab"):
            busy = call(paths=["case"])
            assert not busy["incomplete"] and captures(busy) == captures(result), busy
        exact = write(root, "other/.ignore", "*.py\n")
        with exact.open("ab"):
            busy = call(paths=["other"])
            assert busy["incomplete"] and busy["diagnostics"], busy
    else:
        path = "traverse/only.py"
        folder = write(root, path, "visible").parent
        write(root, "traverse/.ignore", "hidden.py\n")
        write(root, "traverse/hidden.py", "hidden")
        folder.chmod(0o111)
        try:
            assert captures(call(path=path)) == [(path, "visible")]
            selected = call(paths=[path])
            assert captures(selected) == [(path, "visible")] and not selected["incomplete"], selected
            assert call("syntax_tree", path=path)["nodes"]
            assert call(path="traverse/hidden.py").get("isError")
            if os.geteuid() != 0:
                result = call(paths=["traverse"])
                assert result["incomplete"] and result["matches"] == [], result
                assert result["diagnostics"] == [dict(path="traverse", message="Cannot enumerate workspace directory")]
                print("POSIX: explicit traversal and denied directory listing exercised")
        finally:
            folder.chmod(0o755)


def check_selector_spelling(executable, root):
    write(root, "Folder/Upper.PY", "wrong_extension\n")
    write(root, "Folder/match.py", "visible\n")
    write(root, "Folder/.Ignore", "*.py\n")
    write(root, "Folder/.GITIGNORE", "*.py\n")
    if os.name == "nt":
        # Exercise the dynamic normalized-name buffer for both parent and child.
        deep = "/".join(["directory" * 12] * 5)
        write(Path("\\\\?\\" + str(root.resolve())), f"{deep}/Case.py", "long_path\n")
    with session(executable, root) as call:
        if os.name == "nt":
            assert captures(call(path=f"{deep}/Case.py")) == [(f"{deep}/Case.py", "long_path")]
            assert call(path=f"{deep}/case.py").get("isError")
        assert captures(call(path="Folder/match.py")) == [("Folder/match.py", "visible")]
        for path in ("Folder/Match.py", "folder/match.py"):
            assert call(path=path).get("isError"), path
            assert call("syntax_tree", path=path).get("isError"), path
        query = dict(id="names", language="python", query="(identifier) @name")
        for paths, missing, expected in (
            (["Folder/upper.py"], "Folder/upper.py", []),
            (["Folder/upper.py", "Folder/Upper.PY"], "Folder/upper.py", []),
            (["folder/match.py"], "folder", []),
            (["Folder"], None, [("Folder/match.py", "visible")]),
            (["Folder/match.py"], None, [("Folder/match.py", "visible")]),
        ):
            single = call(paths=paths)
            batch = call("batch_search", paths=paths, queries=[query])
            diagnostics = [dict(path=missing, message="Workspace path not found")] if missing else []
            for result in (single, batch):
                assert result["diagnostics"] == diagnostics and result["incomplete"] == bool(missing), result
            assert captures(single) == captures(batch["items"][0]) == expected
        if os.name == "posix" and os.pathconf(root, "PC_NAME_MAX") == 255:
            for length in (127, 128):
                name = "\u00e9" * length
                for result in (call(paths=[name]), call("batch_search", paths=[name], queries=[query])):
                    assert result["diagnostics"] == [dict(path=name, message="Workspace path not found")], result


def check_directory_swap(call, root, outside):
    # Rename either an ordinary directory or an outside link into the same slot.
    live = root / "race"
    parked = root / "parked"
    redirect = root / "redirect"
    write(live, "outside.py", "inside\n")
    junction_or_link(outside, redirect)
    assert captures(call(path="race/outside.py")) == [("race/outside.py", "inside")]
    assert call(path="redirect/outside.py").get("isError")
    stop = threading.Event()
    swapped = threading.Event()
    errors = []

    def swap():
        try:
            while not stop.is_set():
                for source, dest in ((live, parked), (redirect, live), (live, redirect), (parked, live)):
                    while True:
                        try:
                            source.rename(dest)
                            break
                        except PermissionError:
                            if stop.wait(0.001):
                                return
                    if source == redirect:
                        swapped.set()
        except Exception as error:
            errors.append(error)
            swapped.set()

    thread = threading.Thread(target=swap)
    thread.start()
    try:
        assert swapped.wait(5)
        for _ in range(60):
            result = call(path="race/outside.py")
            assert result.get("isError") or captures(result) == [("race/outside.py", "inside")], result
            walked = call(paths=["race"])
            assert captures(walked) in ([], [("race/outside.py", "inside")]), walked
    finally:
        stop.set()
        thread.join(5)
    assert not thread.is_alive() and not errors, errors
    print("Directory replacement during explicit and recursive selection:",
          "junction" if os.name == "nt" else "symlink")


def main():
    executable = str(Path(sys.argv[1]).resolve())
    if os.name == "nt":
        check_windows_volume_root(executable, Path.cwd())
        if unc_directory := os.environ.get("TREEMCP_UNC_TEST_DIR"):
            assert unc_directory.startswith("\\\\"), "Use a writable directory on a configured UNC share"
            check_windows_volume_root(executable, unc_directory)
    with tempfile.TemporaryDirectory() as temp:
        check_projects(executable, Path(temp))
        check_text_content(executable, Path(temp) / "text")
        check_selector_spelling(executable, Path(temp) / "spelling")
        if mount := os.environ.get("TREEMCP_CASE_INSENSITIVE_TEST_DIR"):
            with tempfile.TemporaryDirectory(dir=mount) as mounted:
                root = Path(mounted)
                write(root, "Probe", "")
                assert (root / "probe").is_file(), "The supplied test directory must ignore filename case"
                check_selector_spelling(executable, root)
        check_search_exclusions(executable, Path(temp) / "exclusions")
        check_scope_boundaries(executable, Path(temp) / "scope")
        root = Path(temp) / "workspace"
        root.mkdir()
        outside = root.parent / "outside"
        unfiltered = Path(temp) / "without-defaults"
        marker = write(unfiltered, "docs/a.py", "found\n")
        with session(executable, unfiltered, "--no-default-ignore") as call:
            assert captures(call(paths=["."])) == [("docs/a.py", "found")]
            marker.unlink()
            check_filters(call, unfiltered, outside)
        with session(executable, root) as call:
            check_inputs(call, root)
            check_freshness(call, root)
            check_filters(call, root, outside)
            check_explicit_access(call, root)
            check_unicode_names(call, root)
            source = "int\vvalue = 1;\n"
            write(root, "spaces.cpp", source)
            for selector in (dict(source=source), dict(path="spaces.cpp"), dict(paths=["spaces.cpp"])):
                result = call(language="cpp", **selector)
                assert not result["incomplete"] and not result["hasSyntaxErrors"], result
                match, = result["matches"]
                capture, = match["captures"]
                assert (capture["text"], capture["range"]["startByte"]) == ("value", 4), match
            check_directory_swap(call, root, outside)
            if os.name != "nt":
                root.rename(root.parent / "pinned")
                write(root, "test.py", "wrong_root\n")
                assert captures(call(path="test.py")) == [("test.py", "identifier")]
                print("POSIX: renamed root remained pinned")


if __name__ == "__main__":
    main()

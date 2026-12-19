"""Run as root on a disposable Linux test host with runc, cc and cgroup v2."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

from grammar_trials import LANGUAGES

PROBE = r"""
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <unistd.h>
int main(void) {
    assert(getuid() == 65534 && getgid() == 65534 && getpid() == 1);
    assert(prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) == 1);
    for (int i = 0; i <= 40; i++) assert(prctl(PR_CAPBSET_READ, i) == 0);
    assert(access("/proc/self/fd", R_OK) == 0);
    assert(access("/proc/net/tcp", F_OK) < 0);
    assert(access(OUTSIDE, F_OK) < 0 && errno == ENOENT);
    assert(access("/work/api.py", R_OK) == 0);
    assert(open("/work/api.py", O_WRONLY) < 0 && errno == EROFS);
    assert(open("/work/new", O_CREAT|O_WRONLY, 0600) < 0 && errno == EROFS);
    assert(open("/bin/treemcp", O_WRONLY) < 0);
    assert(socket(AF_INET, SOCK_STREAM, 0) < 0 && errno == EPERM);
    assert(socket(AF_UNIX, SOCK_STREAM, 0) < 0 && errno == EPERM);
    assert(fork() < 0 && errno == EPERM);
    struct rlimit limit;
    assert(!getrlimit(RLIMIT_NOFILE, &limit) && limit.rlim_cur == 512 && limit.rlim_max == 512);
    return 0;
}
"""


def check(package, tmp):
    project = tmp / "project"
    project.mkdir()
    project.chmod(0o777)
    api = project / "api.py"
    api.write_text("def target(): pass\n")
    api.chmod(0o666)
    test = project / "test_api.py"
    test.write_text("from api import target\ndef test_one(): target()\n")
    test.chmod(0o644)
    for ext, source, *_ in LANGUAGES.values():
        fixture = project / f"api.{ext}"
        fixture.write_bytes(source.encode())
        fixture.chmod(0o644)
    dense = project / "dense.py"
    dense.write_bytes(b"a=b\n"*2097152)
    dense.chmod(0o644)
    (tmp / "outside").write_text("not mounted")
    bundle = tmp / "bundle"
    profile = package / "share/doc/treemcp/config/linux-isolated.py"
    subprocess.run([sys.executable, profile, package, project, bundle], check=True)
    path = bundle / "config.json"
    config = json.loads(path.read_text())
    group = Path("/sys/fs/cgroup") / config["linux"]["cgroupsPath"].lstrip("/")
    def command(directory):
        return ["runc", "--root", tmp / "state", "run", "--bundle", directory, "test-"+uuid.uuid4().hex]

    with subprocess.Popen(command(bundle), stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        def call(ident, method, params):
            frame = dict(jsonrpc="2.0", method=method, params=params)
            if ident:
                frame["id"] = ident
            server.stdin.write(json.dumps(frame).encode()+b"\n")
            server.stdin.flush()
            if ident:
                line = server.stdout.readline()
                assert line, server.poll()
                reply = json.loads(line)
                assert reply["id"] == ident and not reply["result"].get("isError"), reply
                return reply["result"]

        call(1, "initialize", dict(protocolVersion="2025-11-25", clientInfo=dict(name="test", version="1"),
                                   capabilities={}))
        call(None, "notifications/initialized", {})
        result = call(2, "tools/call", dict(name="symbol_search", arguments=dict(
            projectRoot="/work", operation="outline", file="api.py")))["structuredContent"]
        assert result["status"] == "complete" and result["evidence"]["entries"][0]["name"] == "target", result
        for ident, args in [(20, dict(operation="tests", file="api.py", target="target")),
                            (21, dict(operation="callers", impact=True,
                                      changes=[dict(file="api.py", startByte=4, endByte=10)]))]:
            data = call(ident, "tools/call", dict(name="symbol_search", arguments=dict(
                projectRoot="/work", scope="test_api.py", **args)))["structuredContent"]
            assert data["status"] == "complete" and data["scanned"]["treeBuilds"] == 2
            assert data["evidence"]["tests" if ident == 20 else "impact"][-1]["edgePath"] == [0]
        for ident, (ext, _, leaf, run, _) in enumerate(LANGUAGES.values(), 10):
            result = call(ident, "tools/call", dict(name="symbol_search", arguments=dict(
                projectRoot="/work", operation="outline", file=f"api.{ext}")))["structuredContent"]
            assert result["status"] == "complete", result
            assert [e["signature"] for e in result["evidence"]["entries"] if e["kind"] == "function"] == [leaf, run]
        selected = [dict(id=str(i), file="api.py", target="target") for i in range(2)]
        sources = call(30, "tools/call", dict(name="symbol_search", arguments=dict(
            projectRoot="/work", operation="source", items=selected)))["structuredContent"]
        assert sources["scanned"]["treeBuilds"] == sources["scanned"]["filesRead"] == 1
        assert [row["source"]["text"] for row in sources["evidence"]["results"]] == ["def target(): pass"] * 2
        for ident, args in [(6, dict(operation="node_at", language="python", startByte=4, maxTextBytes=6)),
                            (8, dict(operation="metrics", breakdown=True)),
                            (31, dict(operation="references", name="target")),
                            (7, dict(operation="definitions", kinds=["function", "variable"], details=True))]:
            data = call(ident, "tools/call", dict(name="symbol_search", arguments=dict(
                projectRoot="/work", file="api.py", **args)))["structuredContent"]
            assert data["status"] == "complete" and data["scanned"]["treeBuilds"] == 1
            if ident == 6:
                assert data["evidence"]["node"]["text"] == "target"
            elif ident == 31:
                assert data["evidence"]["references"][0]["role"] == "definition"
            elif ident == 8:
                assert data["evidence"]["functions"][0]["qualifiedName"] == "target"
            else:
                assert data["evidence"]["items"][0]["matches"][0]["name"] == "target"
        survey = call(32, "tools/call", dict(name="symbol_search", arguments=dict(
            projectRoot="/work", operation="repository_map", scope=["api.py", "test_api.py"])))["structuredContent"]
        assert survey["evidence"]["inventory"]["files"] == 2
        imports = call(33, "tools/call", dict(name="symbol_search", arguments=dict(
            projectRoot="/work", operation="dependencies", scope="api.py", file="test_api.py")))["structuredContent"]
        assert imports["evidence"]["imports"][0]["destination"] == "api.py"
        explanation = call(9, "tools/call", dict(name="query_validate", arguments=dict(
            language="python", query="(_) @node", explain=True)))["structuredContent"]["explanation"]
        assert explanation["patterns"][0]["warnings"] == ["leadingWildcard"]
        for key, value in {"memory.max": "1073741824", "memory.swap.max": "0",
                           "cpu.max": "200000 100000", "pids.max": "24"}.items():
            assert (group/key).read_text().strip() == value, key
        for ident in (3, 4):
            frame = dict(jsonrpc="2.0", id=ident, method="tools/call", params=dict(
                name="syntax_tree", arguments=dict(language="python", path="dense.py")))
            server.stdin.write(json.dumps(frame).encode()+b"\n")
        server.stdin.flush()
        ids = {3, 4}
        for _ in range(2):
            response = json.loads(server.stdout.readline())
            ids.remove(response["id"])
            assert "parser allocation budget" in response["result"]["content"][0]["text"]
        assert call(5, "ping", {}) == {}
        assert "oom_kill 0" in (group/"memory.events").read_text()
        server.stdin.close()
        assert server.wait(timeout=10) == 0 and not server.stdout.read()
    assert not group.exists()
    # Use another fresh rootfs so runc can initialize its /dev symlinks.
    second = tmp / "probe"
    subprocess.run([sys.executable, profile, package, project, second], check=True)
    path = second / "config.json"
    config = json.loads(path.read_text())
    probe = second / "rootfs/bin/probe"
    subprocess.run(["cc", "-x", "c", f'-DOUTSIDE="{tmp}/outside"', "-", "-o", probe], input=PROBE.encode(), check=True)
    config["process"]["args"] = ["/bin/probe"]
    path.write_text(json.dumps(config))
    subprocess.run(command(second), check=True, timeout=20, input=b"")
    assert api.read_text() == "def target(): pass\n" and not (project/"new").exists()
    print("Packaged MCP, EOF, cgroups, rlimits, procfs, UID, capabilities, mounts, sockets and fork passed")


if __name__ == "__main__":
    if not __debug__ or os.geteuid() != 0:
        raise SystemExit("Use root and enable Python assertions on a disposable test host")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp))

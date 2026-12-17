"""Check an incoming workspace graph and measure one persistent MCP server."""

import argparse
import json
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from check_workspace import wire_session, write


def peak_rss(pid):
    if os.name == "nt":
        import psutil
        return psutil.Process(pid).memory_info().peak_wset
    status = Path(f"/proc/{pid}/status").read_text()
    return int(status.split("VmHWM:")[1].split()[0])*1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--profile", action="store_true", help="Require TREEMCP_SEARCH_PROFILE=ON and check phases")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp, "project")
        logs = Path(tmp, "phases")
        logs.mkdir()
        write(root, "api.py", "def target(): pass\n")
        expected = []
        for i in range(999):
            path = f"unit{i:03}.py"
            name = f"entry{i}"
            source = "from api import target\n"
            source += "".join(f"def f{j}(): return {j}\n" for j in range(8))
            if i % 10 == 0:
                expected.append((path, name))
                source += f"def {name}(): target()\n"
            else:
                source += f"def {name}(): f0()\n"
            write(root, path, source)
        params = dict(name="symbol_search", arguments=dict(projectRoot=str(root), file="api.py", target="target",
                      scope=[".", "api.py"], maxFiles=1000, operation="callers"))
        env = os.environ.copy()
        env.pop("TREEMCP_SEARCH_PROFILE_DIR", None)
        if args.profile:
            env["TREEMCP_SEARCH_PROFILE_DIR"] = str(logs)
        timings = []
        servers = []
        with wire_session(args.program.resolve(), root, "--workers", "1", process=servers.append,
                          env=env) as (_, _, request):
            for _ in range(11):
                start = time.perf_counter_ns()
                result = request("tools/call", params)["structuredContent"]
                timings.append((time.perf_counter_ns()-start)/1e6)
                assert result["status"] == "complete" and not result["unresolvedDispatch"]
                assert result["scanned"]["filesRead"] == result["scanned"]["treeBuilds"] == 1000
                assert [(n["path"], n["qualifiedName"]) for n in result["evidence"]["nodes"][1:]] == expected
                assert [(e["caller"], e["callee"]) for e in result["evidence"]["edges"]] == [(i+1, 0) for i in range(100)]
            peak = peak_rss(servers[0].pid)
        if args.profile:
            phases = [record["phases"] for file in logs.glob("*.jsonl") for line in file.read_text().splitlines()
                      if (record := json.loads(line)).get("event") == "finished" and record["tool"] == "symbol_search"]
            assert len(phases) == len(timings)
            assert all(p["read"]["calls"] == p["parse"]["calls"] == 1000 for p in phases)
        print(json.dumps(dict(profile=args.profile, reads=1000, parses=1000, callers=100,
                              medianMs=round(median(timings[1:]), 2), peakMiB=round(peak/2**20, 2),
                              samplesMs=[round(t, 2) for t in timings[1:]])))


if __name__ == "__main__":
    main()

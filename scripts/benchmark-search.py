#!/usr/bin/env python3
"""Compare Release search implementations in persistent MCP sessions."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from check_batch import CORPUS_CASES, corpus_files, corpus_queries, params, query
from check_workspace import wire_session, write


WORKERS = (1, 2, 4, 8)
METHOD = "tools/call"
CORPUS_VERSION = 1
# Short paths keep all 2,000 scanned names inside the symbol metadata budget.
SCALE_DIRS = {10: "a", 100: "b", 1000: "c", 10000: "d"}
SCALE_SHARD = 2000
SCALE_HASHES = {
    "10": "81ad2550fed7e3cb3aefb5c211d67422561204c644d7c1404ddb6129294cdf6c",
    "100": "bd5600ebebe3671005600a9dc004b1e02845c5a4d8d1a0b94afbcd21cb7940b8",
    "1000": "f205d440a0fd7e2f0ded1ccc986a7449a9a22929f29cb8e436ee0603b2e8b39d",
    "10000": "386b3e6a06b54c929aec8aaa5299febadd44b95cc26c54ded7c5904f8ac75d8c",
}
CORPUS_HASHES = {
    "1000": "aed288ea1b1cf760c11a864ac8560730e1e48f18db8898e7203ddd6208cd2e00",
    "10000": "e066771f8b62f2ae5ed1741b95a3344189df763e9b70c3d5532515b547b5ac21",
    "large": "3990ea5ab66d2eb9bf166dcab2aa2e111ee645619440a320f2fde867e7c58c11",
    "dense": "48f0dfad989f94f5d0272e0a3bb3f30e932e91ada337806646f77db05606000b",
    "long": "a07f8551fe7438e9d52abb6928bd5abf30aea444c3840e63cc502283eee47ec3",
    "wide": "a27bbd293d18206ffe0e23c89a0bc08e1c9e5d7ccdfdfe88550e40a9d492b911",
}


def process_resources(pid):
    if sys.platform == "linux":
        proc = Path(f"/proc/{pid}")
        fields = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
        return (int(fields["VmHWM"].split()[0]) * 1024, len(os.listdir(proc / "fd")),
                int(fields["VmRSS"].split()[0]) * 1024)
    if os.name == "nt":
        import ctypes as c
        from ctypes import wintypes as w

        class Memory(c.Structure):
            _fields_ = [("size", w.DWORD), ("faults", w.DWORD), ("peakWorkingSet", c.c_size_t),
                        ("workingSet", c.c_size_t), ("remainingFields", c.c_size_t * 6)]

        kernel = c.WinDLL("kernel32", use_last_error=True)
        psapi = c.WinDLL("psapi", use_last_error=True)
        kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = (w.DWORD, w.BOOL, w.DWORD), w.HANDLE
        kernel.CloseHandle.argtypes = (w.HANDLE,)
        kernel.GetProcessHandleCount.argtypes = (w.HANDLE, c.POINTER(w.DWORD))
        psapi.GetProcessMemoryInfo.argtypes = (w.HANDLE, c.POINTER(Memory), w.DWORD)
        handle = kernel.OpenProcess(0x0410, False, pid)
        if not handle:
            raise c.WinError(c.get_last_error())
        try:
            memory = Memory()
            handles = w.DWORD()
            if not (psapi.GetProcessMemoryInfo(handle, c.byref(memory), c.sizeof(memory)) and
                    kernel.GetProcessHandleCount(handle, c.byref(handles))):
                raise c.WinError(c.get_last_error())
            return memory.peakWorkingSet, handles.value, memory.workingSet
        finally:
            kernel.CloseHandle(handle)
    raise RuntimeError("Resource sampling supports Windows and Linux")


def measured_exchange(connection, mode, specs, pid, resources, profile=None):
    handles = []
    errors = []
    done = threading.Event()

    def sample():
        try:
            while not done.wait(0.01):
                handles.append(process_resources(pid)[1])
        except OSError as error:
            errors.append(error)

    if resources:
        _, handles_before, resident_before = process_resources(pid)
        poller = threading.Thread(target=sample)
        poller.start()
    try:
        payload, result = exchange(connection, mode, specs, profile=profile, resource_pid=pid if resources else None)
    finally:
        if resources:
            done.set()
            poller.join()
    if resources:
        if errors:
            raise errors[0]
        peak, handles_after, resident_after = process_resources(pid)
        result.update(peakResidentBytes=peak, handlesBefore=handles_before, handlesAfter=handles_after,
                      residentBytesBefore=resident_before, residentBytesAfter=resident_after,
                      handlesSampledMax=max([handles_before, handles_after, *handles]))
    result["pid"] = pid
    return payload, result


def single(spec, **scope):
    return {"name": "structural_search", "arguments": {
        **{key: value for key, value in spec.items() if key != "id"}, "deadlineMs": 120000, **scope}}


def generate(root):
    groups = {str(count): corpus_files(count, query_count) for count, query_count in CORPUS_CASES}
    groups.update({
        "large": ((f"large/{i}.py", b"value = 1\n" * 10000) for i in range(8)),
        "dense": ((f"dense/{i // 100}/{i}.py", b"alpha\nbeta\n" * 10) for i in range(1000)),
        "long": ((f"long/{i}.py", (b'x = "' + b"a" * 1400 + b'"\n') * 100) for i in range(8)),
    })

    def wide():
        yield "wide/.gitignore", b"drop*/\n*.txt\n"
        for i in range(128):
            yield f"wide/d{i}/.ignore", b"generated*.py\n!generated-keep.py\n"
            yield f"wide/d{i}/generated-keep.py", b"pass\n"
            for j in range(20):
                yield f"wide/d{i}/generated{j}.py", b"ignored\n"
                yield f"wide/d{i}/data{j}.txt", b"ignored\n"
                yield f"wide/d{i}/data{j}.md", b"wrong extension\n"
                yield f"wide/d{i}/drop/data{j}.py", b"ignored subtree\n"

    groups["wide"] = wide()
    return write_groups(root, groups)


def write_groups(root, groups, byte_counts=None):
    hashes = {}
    for group, files in groups.items():
        digest = hashlib.sha256()
        size = 0
        for path, data in files:
            write(root, path, data)
            digest.update(path.encode() + b"\0" + hashlib.sha256(data).digest())
            size += len(data)
        hashes[group] = digest.hexdigest()
        if byte_counts is not None:
            byte_counts[group] = size
    return hashes


def scale_path(count, i):
    shard, offset = divmod(i, SCALE_SHARD)
    return f"{SCALE_DIRS[count]}/{shard}/{offset // 100}/{offset % 100}.py"


def scale_files(count):
    for i in range(count):
        yield scale_path(count, i), f"def hit{i}(value):\n    return value + {i}\n".encode()


def scale_workloads():
    cases = {}
    for count, directory in SCALE_DIRS.items():
        limits = {"paths": [directory], "deadlineMs": 120000}
        specs = [query(str(i), f'((identifier) @n (#eq? @n "hit{i}"))') for i in (count - 1, count - 2)]
        cases[f"{count}.single"] = "sequential", [single(specs[0], **limits)]
        cases[f"{count}.batch-many"] = "sequential", [params(specs, **limits)]
        cases[f"{count}.definitions"] = "sequential", [
            {"name": "symbol_search", "arguments": {
                "projectRoot": "$WORKSPACE_ROOT", "operation": "definitions", "language": "python",
                "scope": [f"{directory}/{start // SCALE_SHARD}"], "kinds": ["function"],
                "name": f"hit{count - 1}", "maxFiles": SCALE_SHARD, "deadlineMs": 120000}}
            for start in range(0, count, SCALE_SHARD)]
    return cases


def verify_scale(case, payloads):
    size, mode = case.split(".")
    count = int(size)

    def expected(i):
        name = f"hit{i}"
        end = 4 + len(name)
        return {"name": name, "path": scale_path(count, i),
                "range": dict(startByte=4, endByte=end, startRow=0, endRow=0, startColumn=4, endColumn=end)}

    if mode == "definitions":
        assert len(payloads) == math.ceil(count / SCALE_SHARD)
        for shard, payload in enumerate(payloads):
            start = shard * SCALE_SHARD
            paths = [scale_path(count, i) for i in range(start, min(start + SCALE_SHARD, count))]
            last = shard == len(payloads) - 1
            assert payload["status"] == ("complete" if last else "empty") and not payload["limitsReached"]
            assert payload["scanned"] == dict(files=sorted(paths), filesTruncated=False,
                                               filesRead=len(paths), treeBuilds=len(paths))
            item, = payload["evidence"]["items"]
            assert item["kind"] == "function" and item["matches"] == ([expected(count - 1)] if last else [])
        return
    reply, = payloads
    assert not (reply["incomplete"] or reply["truncated"] or reply["diagnostics"])
    if mode == "batch-many":
        assert not reply["deadlineExceeded"]
        assert reply["stats"] == dict(filesVisited=count, filesRead=count, filesParsed=count,
                                      treeBuilds=count, queryExecutions=2 * count)
        payloads = reply["items"]
        assert [item["id"] for item in payloads] == [str(count - 1), str(count - 2)]
    for offset, item in enumerate(payloads):
        hit = expected(count - 1 - offset)
        assert not (item["truncated"] or item["incomplete"] or item["hasSyntaxErrors"])
        assert item["matches"] == [dict(path=hit["path"], patternIndex=0, capturesTruncated=False, captures=[
            dict(name="n", text=hit["name"], textTruncated=False, range=hit["range"])])]


def workloads():
    def series(scope, specs):
        limits = {"paths": [scope], "deadlineMs": 120000}
        singles = [single(spec, **limits) for spec in specs]
        return singles, params(specs[:1], **limits), params(specs, **limits)

    cases = {}
    for count, query_count in CORPUS_CASES:
        specs = corpus_queries(query_count)[:2]
        singles, batch_one, batch_many = series(str(count), specs)
        cases.update({(f"{count}.{name}"): mode for name, mode in {
            "single": ("sequential", singles[:1]), "sequential": ("sequential", singles),
            "concurrent": ("concurrent", singles), "batch-one": ("sequential", [batch_one]),
            "batch-many": ("sequential", [batch_many]),
        }.items()})
    missing = query("missing", '((identifier) @n (#eq? @n "missing"))')
    early = query("early", maxMatches=1)
    long = query("long", "(string) @s", maxMatches=200)
    for scope, spec in [("wide", missing), ("large", missing), ("dense", early), ("long", long)]:
        singles, batch_one, _ = series(scope, [spec])
        cases[f"{scope}.single"] = "sequential", singles
        cases[f"{scope}.batch"] = "sequential", [batch_one]
    cases["dense.batch-full"] = "sequential", [series("dense", [query("dense")])[1]]
    cases["dense.batch-sparse"] = "sequential", [series("dense", [missing])[1]]
    cases["mixed"] = "mixed", [params([missing], paths=["large"], deadlineMs=120000),
                               single(missing, paths=["large"]), single(query("short"), source="short\n")]
    cases["long.free"] = "free", [params([long], paths=["long"], deadlineMs=120000)]
    cases["long.paused"] = "paused", [params([long], paths=["long"], deadlineMs=120000)]
    return cases


def data(reply):
    result = reply["result"]
    assert not result.get("isError"), result
    structured = result["structuredContent"]
    assert json.loads(result["content"][0]["text"]) == structured
    return structured


def profile_events(path, offset):
    if not path.exists():
        return
    with path.open("rb") as stream:
        stream.seek(offset)
        for line in stream:
            if not line.endswith(b"\n"):
                break
            offset += len(line)
            yield json.loads(line), offset


def await_profile(path, offset, select):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        for event, offset in profile_events(path, offset):
            if select(event):
                return event, offset
        time.sleep(0.002)
    raise RuntimeError(f"No matching search profile event from {path}")


def exchange_once(connection, mode, requests, profile=None, resource_pid=None):
    send, receive, _ = connection
    replies = {}
    started = {}
    begin = time.perf_counter_ns()
    if mode in ("free", "paused"):
        offset = profile.stat().st_size if profile and profile.exists() else 0
        batch = send(METHOD, requests[0])
        sample = {}
        if mode == "paused":
            ready, offset = await_profile(profile, offset, lambda e: e["event"] == "replyReady" and e["id"] == batch)
            write_started, offset = await_profile(
                profile, offset, lambda e: e["event"] == "outputWriteStarted" and e["bytes"] > 65536)
            write_offset = offset
            sample.update(batchReadyNs=ready["timeNs"], outputWriteStartedNs=write_started["timeNs"],
                          outputWriteBytes=write_started["bytes"])
            if resource_pid is not None:
                sample["residentBytesWithBlockedOutput"] = process_resources(resource_pid)[2]
        else:
            reply, size = receive()
            received = time.perf_counter_ns()
        ping_sent = time.perf_counter_ns()
        ping = send("ping", {})
        ping_events = ("pingInput", "pingReceived", "wireSerialize")
        if mode == "paused":
            for event in ping_events:
                stamp, offset = await_profile(profile, offset, lambda e: e["event"] == event and e.get("id") == ping)
                sample[event + "Ns"] = stamp["timeNs"]
            reply, size = receive()
            received = time.perf_counter_ns()
            assert size == sample["outputWriteBytes"], (size, sample)
        assert reply["id"] == batch, reply
        ping_reply, _ = receive()
        ping_received = time.perf_counter_ns()
        assert ping_reply["id"] == ping and ping_reply["result"] == {}, ping_reply
        if mode == "paused":
            drained, _ = await_profile(profile, write_offset, lambda e: e["event"] == "outputQueuedBytes"
                                       and e["bytes"] < sample["outputWriteBytes"])
            assert sample["pingReceivedNs"] <= drained["timeNs"], "Writer drained the batch before ping handling"
            sample["batchWriteFinishedNs"] = drained["timeNs"]
        if mode == "free" and profile:
            for stamp, _ in profile_events(profile, offset):
                if stamp.get("id") == ping and stamp["event"] in ping_events:
                    sample[stamp["event"] + "Ns"] = stamp["timeNs"]
        sample.update(elapsedNs=ping_received - begin, wireBytes=size, replyNs=[received - begin], ids=[batch],
                      pingId=ping, pingSentClientNs=ping_sent, pingReceivedClientNs=ping_received,
                      batchReceivedClientNs=received, pingNs=ping_received - ping_sent, cancelledId=None)
        return [data(reply)], sample
    for index, spec in enumerate(requests):
        if mode == "mixed" and index == 2:
            # Let the competing requests enter the pool before injecting the short search.
            time.sleep(0.005)
        sent_at = time.perf_counter_ns()
        identifier = send(METHOD, spec)
        started[identifier] = sent_at
        if mode == "sequential":
            reply, size = receive()
            assert reply["id"] == identifier, reply
            replies[identifier] = reply, size, time.perf_counter_ns() - sent_at
    cancelled = None
    if mode == "mixed":
        cancelled = list(started)[1]
        send("notifications/cancelled", {"requestId": cancelled}, notify=True)
    if mode != "sequential":
        expected = started.keys() - {cancelled}
        while not expected.issubset(replies):
            reply, size = receive()
            identifier = reply["id"]
            assert identifier in started and identifier not in replies, reply
            replies[identifier] = reply, size, time.perf_counter_ns() - started[identifier]
    elapsed = time.perf_counter_ns() - begin
    if cancelled is not None:
        # Publication and cancellation are serialized on the protocol thread. Its ping reply
        # follows any already-published result, including one behind both expected replies.
        fence = send("ping", {})
        while True:
            reply, _ = receive()
            if reply["id"] == fence:
                assert reply.get("result") == {}, reply
                break
            assert reply["id"] == cancelled and cancelled not in replies, reply
            replies[cancelled] = reply, 0, 0
        if cancelled in replies:
            for reply, _, _ in replies.values():
                data(reply)
            return None
    ordered = [replies[key] for key in started if key != cancelled]
    sample = {"elapsedNs": elapsed, "wireBytes": sum(size for _, size, _ in ordered),
              "replyNs": [duration for _, _, duration in ordered], "ids": list(started), "cancelledId": cancelled}
    return [data(reply) for reply, _, _ in ordered], sample


def exchange(connection, mode, requests, profile=None, resource_pid=None):
    for attempt in range(1, 4):
        result = exchange_once(connection, mode, requests, profile=profile, resource_pid=resource_pid)
        if result is not None:
            if mode == "mixed":
                result[1]["cancelRaceRetries"] = attempt - 1
            return result
    raise RuntimeError("Mixed workload completed before cancellation in three consecutive attempts")


def verify_sparse(case, payloads):
    count, _, mode = case.partition(".")
    if not count.isdigit():
        return
    payloads = payloads[0]["items"] if mode.startswith("batch-") else payloads
    for i, payload in enumerate(payloads):
        text = f"hit{i}"
        assert not (payload["truncated"] or payload["incomplete"] or payload["hasSyntaxErrors"])
        assert payload["matches"] == [{"path": f"{count}/0/{i}.py", "patternIndex": 0,
                                       "capturesTruncated": False, "captures": [{
                                           "name": "n", "text": text, "textTruncated": False,
                                           "range": {"startByte": 0, "endByte": len(text), "startRow": 0,
                                                     "endRow": 0, "startColumn": 0, "endColumn": len(text)},
                                       }]}], payload


def summary(values):
    return {"median": statistics.median(values), "min": min(values), "max": max(values),
            "p95": sorted(values)[math.ceil(0.95 * len(values)) - 1] if len(values) >= 40 else None}


def scale_throughput(case, source_bytes):
    # All scale requests together cover one corpus, including sharded definitions.
    case["sourceBytes"] = source_bytes
    for config in case["configurations"]:
        for sample in config["samples"]:
            sample["sourceKbitPerSecond"] = source_bytes * 8_000_000 / sample["elapsedNs"]
        config["sourceKbitPerSecond"] = summary([s["sourceKbitPerSecond"] for s in config["samples"]])


def regressions(cases, args):
    def check(name, workers, metric, baseline, candidate, limit):
        if candidate > baseline * limit:
            return f"{name} at {workers} workers, {metric} ratio {candidate / baseline:.3f} exceeds {limit:.3f}"
        return None

    failures = []
    for name, group in cases.items():
        configurations = {(entry["workers"], entry["binary"]): entry for entry in group["configurations"]}
        for workers in args.workers:
            baseline, candidate = configurations[workers, 0], configurations[workers, 1]
            if args.max_median_ratio and not name.endswith(".tail"):
                failures.append(check(name, workers, "median", baseline["elapsedNs"]["median"],
                                      candidate["elapsedNs"]["median"], args.max_median_ratio))
            if args.max_short_p95_ratio and name == "mixed.tail":
                failures.append(check(name, workers, "short p95", baseline["shortNs"]["p95"],
                                      candidate["shortNs"]["p95"], args.max_short_p95_ratio))
            if args.max_memory_ratio:
                peak = [max(s["peakResidentBytes"] for s in entry["samples"]) for entry in (baseline, candidate)]
                failures.append(check(name, workers, "peak resident memory", *peak, args.max_memory_ratio))
    return [failure for failure in failures if failure]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", action="append", type=lambda value: Path(value).resolve(), required=True,
                        help="First binary supplies the one-worker oracle. Additional binaries are interleaved.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--tail-repeats", type=int, default=0, help="Separate tail-latency series, at least 40.")
    parser.add_argument("--tail-case", action="append", choices=workloads().keys(), help="Defaults to the mixed workload.")
    parser.add_argument("--case", action="append", choices=workloads().keys())
    parser.add_argument("--scale", action="store_true",
                        help="Run single, batch and definition searches over 10, 100, 1000 and 10000 Python files.")
    parser.add_argument("--workers", type=int, nargs="+", default=WORKERS, choices=WORKERS)
    parser.add_argument("--metadata", type=Path, help="JSON with revisions, build commands, Qt, compiler and storage.")
    parser.add_argument("--resources", action="store_true", help="Sample process memory and handle/descriptor counts.")
    parser.add_argument("--profiles", type=Path, help="New directory for per-process output from profiled builds.")
    parser.add_argument("--batch-buffer", action="append", type=int, metavar="MATCHES",
                        help="Override the batch collector size in a profiled build. Set once per binary.")
    parser.add_argument("--max-median-ratio", type=float)
    parser.add_argument("--max-short-p95-ratio", type=float)
    parser.add_argument("--max-memory-ratio", type=float)
    args = parser.parse_args()
    if args.scale and (args.case or args.tail_repeats):
        parser.error("--scale uses its own cases and cannot be combined with --case or tail series")
    if args.warmups < 0 or args.repeats < 1 or (args.tail_repeats != 0 and args.tail_repeats < 40):
        parser.error("use nonnegative warmups, positive repeats and at least 40 tail repeats")
    if args.batch_buffer and (len(args.batch_buffer) != len(args.binary) or
                              any(not 1 <= size <= 64 for size in args.batch_buffer)):
        parser.error("use one batch buffer size in the range 1–64 per binary")
    gates = [value for value in (args.max_median_ratio, args.max_short_p95_ratio, args.max_memory_ratio)
             if value is not None]
    if gates and (len(args.binary) != 2 or any(not math.isfinite(value) or value <= 0 for value in gates)):
        parser.error("gates require exactly two binaries and positive finite ratios")
    tail_cases = (args.tail_case or ["mixed"]) if args.tail_repeats else []
    if args.tail_case and not args.tail_repeats:
        parser.error("--tail-case requires --tail-repeats")
    if args.max_short_p95_ratio and "mixed" not in tail_cases:
        parser.error("the short p95 gate requires a mixed tail series")
    if args.max_memory_ratio and not args.resources:
        parser.error("the memory gate requires --resources")
    cases = scale_workloads() if args.scale else workloads()
    selected = args.case or [case for case in cases if case != "long.paused"]
    if "long.paused" in [*selected, *tail_cases] and not args.profiles:
        parser.error("long.paused requires --profiles and binaries built with the writer profile event")
    configurations = [(i, w) for w in args.workers for i in range(len(args.binary))]
    if args.profiles:
        args.profiles = args.profiles.resolve()
        args.profiles.mkdir()
        os.environ["TREEMCP_SEARCH_PROFILE_DIR"] = str(args.profiles)
    environments = [dict(os.environ, TREEMCP_BATCH_BUFFER_MATCHES=str(size)) for size in args.batch_buffer or ()]
    output = {"command": sys.argv, "platform": platform.platform(), "machine": platform.machine(),
              "processor": platform.processor(), "logicalCpus": os.cpu_count(), "tempDirectory": tempfile.gettempdir(),
              "cache": "natural OS cache with explicit warmups; cache is not cleared", "corpusVersion": CORPUS_VERSION,
              "binaries": [dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                           for path in args.binary], "warmups": args.warmups, "repeats": args.repeats,
              "tailRepeats": args.tail_repeats, "metadata": json.loads(args.metadata.read_text(encoding="utf-8-sig"))
              if args.metadata else {}, "batchBuffers": args.batch_buffer, "cases": {}}
    with tempfile.TemporaryDirectory(prefix="treemcp-speed-") as directory:
        root = Path(directory).resolve()
        if args.scale:
            output["corpusVersion"] = "scale-1"
            source_bytes = {}
            output["corpusSha256"] = write_groups(root, {str(n): scale_files(n) for n in SCALE_DIRS}, source_bytes)
            assert output["corpusSha256"] == SCALE_HASHES, "Scale corpus changed"
        else:
            output["corpusSha256"] = generate(root)
            assert output["corpusSha256"] == CORPUS_HASHES, "Corpus changed without updating its version and manifest"
        runs = [(name, name, args.repeats) for name in selected]
        runs += [(name + ".tail", name, args.tail_repeats) for name in tail_cases]
        for label, case, repeats in runs:
            mode, requests = cases[case]
            # Keep the recorded workload identical across temporary directories.
            specs = [dict(spec, arguments=dict(spec["arguments"], projectRoot=str(root)))
                     if spec["name"] == "symbol_search" else spec for spec in requests]
            print(label, flush=True)
            with wire_session(args.binary[0], root, "--workers", "1", env=environments[0] if environments else None) as connection:
                oracle, _ = exchange(connection, "sequential" if mode in ("paused", "free") else mode, specs)
                if args.scale:
                    verify_scale(case, oracle)
                else:
                    verify_sparse(case, oracle)
            samples = {config: [] for config in configurations}
            with ExitStack() as stack:
                pids = {}
                connections = {config: stack.enter_context(wire_session(
                    args.binary[config[0]], root, "--workers", str(config[1]),
                    env=environments[config[0]] if environments else None,
                    process=lambda child, config=config: pids.update({config: child.pid}))) for config in configurations}
                for iteration in range(args.warmups + repeats):
                    offset = iteration % len(configurations)
                    for config in configurations[offset:] + configurations[:offset]:
                        pid = pids[config]
                        profile = args.profiles / f"{pid}.jsonl" if args.profiles else None
                        payload, sample = measured_exchange(connections[config], mode, specs, pid, args.resources, profile)
                        assert payload == oracle, (label, config, "response differs from the one-worker baseline")
                        group = case.split(".")[0]
                        file_count = int(group) if group.isdigit() else {
                            "large": 8, "wide": 128, "dense": 1000, "long": 8, "mixed": 8}[group]
                        if case not in {"dense.single", "long.single"}:
                            traversals = len(specs) if case.endswith((".sequential", ".concurrent")) else 1
                            sample["filesPerSecond"] = file_count * traversals * 1e9 / sample["elapsedNs"]
                        if iteration >= args.warmups:
                            samples[config].append(sample)
            output["cases"][label] = {"requests": requests, "oracle": oracle, "configurations": [
                {"binary": index, "workers": workers, "samples": values,
                 "elapsedNs": summary([sample["elapsedNs"] for sample in values]),
                 **({"shortNs": summary([sample["replyNs"][-1] for sample in values])} if mode == "mixed" else {})}
                for (index, workers), values in samples.items()]}
            if args.scale:
                result = output["cases"][label]
                scale_throughput(result, source_bytes[case.split(".")[0]])
                for config in result["configurations"]:
                    print(f"  binary {config['binary']}, workers {config['workers']}: "
                          f"{config['sourceKbitPerSecond']['median']:.2f} kbit/s", flush=True)
            args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
        for binary in output["binaries"]:
            times = []
            for _ in range(args.warmups + args.repeats):
                started = time.perf_counter_ns()
                subprocess.run([binary["path"], "--version"], capture_output=True, check=True, timeout=10)
                times.append(time.perf_counter_ns() - started)
            binary["cliStartup"] = {"samplesNs": times[args.warmups:], **summary(times[args.warmups:])}
    failures = regressions(output["cases"], args) if gates else []
    if gates:
        output["regressionFailures"] = failures
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()

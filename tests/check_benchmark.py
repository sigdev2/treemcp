"""Exercise mixed benchmark samples with both possible cancellation outcomes."""

from collections import deque
import json
import os
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory

from check_workspace import wire_session


benchmark = run_path(str(Path(__file__).resolve().parents[1] / "scripts/benchmark-search.py"))
exchange = benchmark["exchange"]


def check_scale_throughput():
    # Count the input bytes once, even for a batch or a sequence of disjoint scopes.
    sizes = {}
    with TemporaryDirectory() as tmp:
        benchmark["write_groups"](Path(tmp), {"small": [("a.py", b"x\n"), ("b.py", "π\n".encode())]}, sizes)
    assert sizes == {"small": 5}
    samples = [{"elapsedNs": ns, "wireBytes": 321} for ns in (1000000, 4000000, 2000000)]
    config = {"samples": samples}
    case = {"requests": [{}, {}], "configurations": [config]}
    benchmark["scale_throughput"](case, sizes["small"])
    assert case["sourceBytes"] == 5
    assert [s["sourceKbitPerSecond"] for s in samples] == [40, 10, 20]
    assert config["sourceKbitPerSecond"] == {"min": 10, "max": 40, "median": 20, "p95": None}


def check_mixed(outcomes):
    replies = deque()
    ids = []
    result = {"structuredContent": {}, "content": [{"text": "{}"}]}
    next_id = 0
    attempts = iter(outcomes)

    def send(method, params, notify=False):
        nonlocal next_id
        if notify:
            assert method == "notifications/cancelled" and params["requestId"] == ids[1]
            for index in next(attempts):
                replies.append({"id": ids[index], "result": result})
            ids.clear()
            return None
        next_id += 1
        if method == "ping":
            replies.append({"id": next_id, "result": {}})
        else:
            ids.append(next_id)
        return next_id

    def receive():
        return replies.popleft(), 10

    try:
        payload, sample = exchange((send, receive, None), "mixed", [{}, {}, {}])
    finally:
        assert not replies and not ids
    assert payload == [{}, {}] and sample["wireBytes"] == 20
    assert sample["cancelRaceRetries"] == len(outcomes) - 1


def check_retries():
    check_mixed([[0, 2]])
    check_mixed([[1, 0, 2], [0, 2, 1], [2, 0]])
    try:
        check_mixed([[0, 1, 2]] * 3)
    except RuntimeError as error:
        assert "three consecutive attempts" in str(error)
    else:
        raise AssertionError("Expected bounded retries after repeated publication before cancellation")


def check_serialization(executable):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "one.py").write_text("alpha\n", encoding="utf-8")
        spec = {"language": "python", "query": "(identifier) @name"}
        requests = [
            {"name": "structural_search", "arguments": {**spec, "source": "alpha\n"}},
            {"name": "batch_search", "arguments": {"paths": ["one.py"], "queries": [{**spec, "id": "q"}]}},
        ]
        sizes = {}
        env = dict(os.environ, TREEMCP_SEARCH_PROFILE_DIR=str(root))
        children = []
        with wire_session(executable, root, env=env, process=children.append) as connection:
            send, receive, request = connection
            tools = request("tools/list", {})["tools"]
            assert tools and not any(t.get("annotations", {}).get("readOnlyHint") for t in tools)
            for params in requests:
                ident = send("tools/call", params)
                reply, sizes[ident] = receive()
                assert reply["id"] == ident and "structuredContent" in reply["result"]
            (root / "dense.py").write_text("alpha\n" * 2000, encoding="utf-8")
            dense = {"name": "batch_search", "arguments": {"paths": ["dense.py"], "maxTotalMatches": 1,
                     "queries": [{**spec, "id": "dense"}]}}
            dense_id = send("tools/call", dense)
            reply, _ = receive()
            item, = reply["result"]["structuredContent"]["items"]
            assert reply["id"] == dense_id and item["truncated"] and len(item["matches"]) == 1
            dense["arguments"]["queries"][0]["query"] = "(identifier)"
            empty_id = send("tools/call", dense)
            reply, _ = receive()
            item, = reply["result"]["structuredContent"]["items"]
            assert reply["id"] == empty_id and item["truncated"] and len(item["matches"]) == 1
            assert not item["matches"][0]["captures"]
            sparse = {"paths": ["one.py"], "maxTotalMatches": 1,
                      "queries": [{**spec, "id": str(i)} for i in range(16)]}
            sparse_id = send("tools/call", {"name": "batch_search", "arguments": sparse})
            reply, _ = receive()
            items = reply["result"]["structuredContent"]["items"]
            assert reply["id"] == sparse_id and [len(i["matches"]) for i in items] == [1] + [0] * 15
            assert [i["truncated"] for i in items] == [False] + [True] * 15
            profile = root / f"{children[0].pid}.jsonl"
            (root / "wide.py").write_text(("'a" + "x" * 900 + "'\n") * 200, encoding="utf-8")
            wide = {"name": "batch_search", "arguments": {"paths": ["wide.py"], "queries": [
                {"language": "python", "id": "wide", "query": "(string) @text", "maxMatches": 200}]}}
            limited_id = send("tools/call", {"name": "batch_search", "arguments": {
                **wide["arguments"], "maxResponseBytes": 131072}})
            reply, size = receive()
            item, = reply["result"]["structuredContent"]["items"]
            assert reply["id"] == limited_id and size <= 131072 and item["truncated"] and not item["incomplete"]
            delivered = len(item["matches"])
            free, free_sample = exchange(connection, "free", [wide], profile=profile)
            paused, paused_sample = exchange(connection, "paused", [wide], profile=profile)
            assert free == paused and paused_sample["wireBytes"] > 65536
            for sample in (free_sample, paused_sample):
                assert sample["pingInputNs"] <= sample["pingReceivedNs"] <= sample["wireSerializeNs"]
                assert sample["batchReceivedClientNs"] < sample["pingReceivedClientNs"]
            assert paused_sample["batchReadyNs"] <= paused_sample["outputWriteStartedNs"] <= paused_sample["pingInputNs"]
            assert paused_sample["pingReceivedNs"] <= paused_sample["batchWriteFinishedNs"]
            assert free_sample["batchReceivedClientNs"] <= free_sample["pingSentClientNs"]
        events = [json.loads(line) for f in root.glob("*.jsonl") for line in f.read_text().splitlines()]
        # Single encodes the entry and text content. Batch encodes the empty
        # envelope twice, the entry once and the final text content.
        for ident, expected_calls in zip(sizes, (2, 4)):
            finished, = [r for r in events if r.get("id") == ident and r["event"] == "finished"]
            wire, = [r for r in events if r.get("id") == ident and r["event"] == "wireSerialize"]
            assert finished["phases"]["serialize"]["calls"] == expected_calls, finished
            assert wire["bytes"] == sizes[ident] and wire["ns"] >= 0 and wire["preparedInWorker"], wire
        for ident in (dense_id, empty_id):
            phases, = [r["phases"] for r in events if r.get("id") == ident and r["event"] == "finished"]
            # Neither later byte ranges nor duplicate empty matches displace the first hit.
            assert 1 <= phases["batchCopy"]["calls"] <= 65, phases
            assert [phases[name]["calls"] for name in ("batchInsert", "batchEvict")] == [1, 0]
            assert phases["compileNative"]["calls"] == phases["compilePostprocess"]["calls"] == 1
        sparse_phases, = [r["phases"] for r in events if r.get("id") == sparse_id and r["event"] == "finished"]
        assert sparse_phases["batchCopy"]["calls"] == 1, sparse_phases
        limited, = [r["phases"] for r in events if r.get("id") == limited_id and r["event"] == "finished"]
        # Each capture alone costs at least 903 bytes twice. Retain at most
        # the prefix through the first oversized hit, even with 200 slots.
        retained = limited["batchInsert"]["calls"] - limited["batchEvict"]["calls"]
        assert 0 < delivered <= retained <= 73, (delivered, retained)
        for event in ("readyBytes", "outputQueuedBytes"):
            observed = [r["bytes"] for r in events if r["event"] == event]
            assert max(observed) > 0 and observed[-1] == 0, (event, observed)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        check_serialization(Path(sys.argv[1]).resolve())
    else:
        check_retries()
        check_scale_throughput()

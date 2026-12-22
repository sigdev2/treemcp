"""Deterministic MCP workloads and independent expectations for the Linux soak."""

from collections import Counter
import random
import time

from check_batch import complete, corpus_files, corpus_queries, params, query
from check_concurrency import cancel, search
from check_symbols import FIXTURES
from check_workspace import check_invalid_workspace, project_params, release_params, span, write


SIZES = (10, 100, 1000, 10000)
WEIGHTS = dict(classic=5, symbols=3, graph=3, repository=3, scan=2, analysis=1, edits=1, projects=1, recovery=1)
# Reserve one entire round before sending anything. Initialization uses ID 1.
SESSION_LIMIT = 16384
MAX_ROUND_IDS = 10
API = "kit/api.py"
TEST = "kit/test_api.py"
FUNCTION = "def run(): return 42"
TEST_FUNCTION = "def test_run(): run()"


def pace(seconds, last_id):
    """Target elapsed time after a burst, allowing two setup IDs and one final burst."""
    slot = max(0.025, seconds / (SESSION_LIMIT - MAX_ROUND_IDS - 2))
    return min(seconds, (last_id - 2) * slot)


def prepare(root, classic):
    for path, name in [("a", "alpha"), ("b", "beta")]:
        write(root, f"load/{path}.py", f"def {name}():\n    pass\n" + "a=b\n" * 6000)
    if classic:
        return
    write(root, API, FUNCTION + "\n")
    write(root, TEST, "from kit.api import run\n" + TEST_FUNCTION + "\n")
    write(root, "kit/other.py", "def run(): pass\n")
    for a, b in (("a", "b"), ("b", "a")):
        write(root, f"kit/{a}.ts", f'import {{{b}}} from "./{b}";\nexport function {a}(){{{b}();}}\n')
    for ext, source, *_ in FIXTURES.values():
        write(root, "poly/sample." + ext, source)
    for name in ("east", "west"):
        write(root.parent / name, "same.py", f"{name}\n")
    write(root, "mutable/keep.py", "def keep(): pass\n")
    for size in SIZES:
        for path, source in corpus_files(size, 2):
            # Keep the two sparse batch hits, but give the large graph real declarations.
            if size == 1000 and source == b"pass\n":
                index = path.rsplit("/", 1)[-1].removesuffix(".py")
                source = f"def f{index}(): pass\n"
            write(root, path, source)


def content(reply):
    assert "error" not in reply and not reply["result"].get("isError"), reply
    return reply["result"]["structuredContent"]


def captures(item):
    assert not item["incomplete"] and not item["truncated"], item
    return [(m["path"], m["captures"][0]["text"]) for m in item["matches"]]


class Client:
    """Measure from send to reply, including queue time and interleaved calls."""

    def __init__(self, connection, root, observe, classic):
        self.send, self.receive, _ = connection
        self.root = root
        self.observe = observe
        self.pending = {}
        self.last_id = 1
        self.workspace = {} if classic else dict(workspaceId=self.register(root))

    def start(self, spec, label=None):
        now = time.monotonic()
        self.last_id = self.send("tools/call", spec)
        self.pending[self.last_id] = (label or spec["name"], now)
        return self.last_id

    def read(self):
        reply, _ = self.receive()
        ident = reply["id"]
        label, start = self.pending.pop(ident)
        self.observe(label + (".rejected" if "error" in reply else ""), start)
        return reply

    def call(self, spec, label=None):
        ident = self.start(spec, label)
        reply = self.read()
        assert reply["id"] == ident, reply
        return content(reply)

    def register(self, path):
        result = self.call(project_params(path))
        assert result["matches"] and result["workspaceId"], result
        return result["workspaceId"]

    def symbol(self, op, **args):
        return dict(name="symbol_search", arguments=dict(operation=op, projectRoot=str(self.root), **args))

    def plan(self, op, status="complete", label=None, **args):
        data = self.call(self.symbol(op, **args), label or op)
        assert data["status"] == status and data["absenceSupported"] == (status == "empty"), (op, data)
        return data


class Workload:
    def __init__(self, classic, seed):
        self.classic_only = classic
        self.rng = random.Random(seed)
        self.schedule = []
        self.counts = Counter()
        self.rounds = Counter()
        self.current = None

    def run_round(self, client):
        if not self.schedule:
            self.schedule = ["classic"] if self.classic_only else list(Counter(WEIGHTS).elements())
            self.rng.shuffle(self.schedule)
        self.current = self.schedule.pop()
        before = client.last_id
        getattr(self, self.current)(client)
        assert not client.pending and 0 < client.last_id - before <= MAX_ROUND_IDS, self.current
        assert client.last_id <= SESSION_LIMIT
        self.rounds[self.current] += 1

    def verify(self):
        required = ["batch", "overload", "cancelled", "editSearch"]
        if not self.classic_only:
            assert self.rounds.keys() == WEIGHTS.keys(), self.rounds
            required += ["graphCancelled", "deadline", "recovered", *(f"scan{n}" for n in SIZES),
                         *("grammar." + lang for lang in FIXTURES)]
            assert self.rounds["repository"] >= 3 and self.rounds["graph"] >= 3, self.rounds
        assert all(self.counts[key] for key in required), (required, self.counts)

    def classic(self, c):
        paths = ["load/a.py", "load/b.py"]
        self.rng.shuffle(paths)
        batch = params([query("functions", "(function_definition name: (identifier) @n)")],
                       paths=paths, deadlineMs=30000, **c.workspace)
        first = c.start(batch)
        second = c.start(batch)
        stopped = c.start(search(path=paths[0], maxMatches=1, **c.workspace))
        cancel(c.send, stopped)
        marker = f"edited_{self.rng.getrandbits(64):016x}"
        write(c.root, "marker.py", marker + "\n")
        fresh = c.start(search(paths=["marker.py"], **c.workspace))
        now = time.monotonic()
        c.last_id = fence = c.send("ping", {})
        c.pending[fence] = ("ping", now)
        while c.pending.keys() - {stopped}:
            reply = c.read()
            ident = reply["id"]
            if ident == stopped:
                assert content(reply)["matches"], reply
            elif ident == second and "error" in reply:
                assert reply["error"] == {"code": -32001, "message": "Search scheduler at capacity"}, reply
                self.counts["overload"] += 1
            elif ident in (first, second):
                item, = complete(content(reply))
                assert sorted(captures(item)) == [("load/a.py", "alpha"), ("load/b.py", "beta")]
                self.counts["batch"] += 1
            elif ident == fresh:
                assert captures(content(reply)) == [("marker.py", marker)], reply
                self.counts["editSearch"] += 1
            else:
                assert ident == fence and reply["result"] == {}, reply
        self.counts["cancelled" if c.pending.pop(stopped, None) else "completedBeforeCancel"] += 1

    def symbols(self, c):
        # Three rounds cover all grammars once per schedule, even across process rotations.
        for lang in list(FIXTURES)[self.rounds["symbols"] % 3::3]:
            ext, source, _, qualified, signature = FIXTURES[lang]
            path = "poly/sample." + ext
            data = c.plan("definitions", language=lang, file=path, name="run", kinds=["function"], details=True)
            item, = data["evidence"]["items"]
            hit, = item["matches"]
            assert (hit["path"], hit["qualifiedName"], hit["signature"], hit["range"]) == (
                path, qualified, signature, span(source, "run")), (lang, hit)
            self.counts["grammar." + lang] += 1
        refs = c.plan("references", file=TEST, name="run")["evidence"]["references"]
        assert [(r["path"], r["name"], r["role"]) for r in refs] == [(TEST, "run", "import"), (TEST, "run", "call")]
        items = [dict(id="one", file=API), dict(id="two", file=TEST)]
        outlines = c.plan("outline", items=items)["evidence"]["results"]
        assert [(r["id"], r["status"], [e["name"] for e in r["entries"]]) for r in outlines] == [
            ("one", "complete", ["run"]), ("two", "complete", ["test_run"])]
        sources = c.plan("source", items=[dict(items[0], target="run"), dict(items[1], target="test_run")])
        rows = sources["evidence"]["results"]
        assert [(r["id"], r["status"], r["source"]["text"]) for r in rows] == [
            ("one", "complete", FUNCTION), ("two", "complete", TEST_FUNCTION)]

    def graph(self, c):
        op = ("callers", "callees", "tests")[self.rounds["graph"] % 3]
        forward = op == "callees"
        impact = op == "callers"
        args = dict(file=TEST, target="test_run") if forward else dict(file=API, target="run")
        if impact:
            args.update(impact=True, maxFiles=1024)
        data = c.plan(op, label="callers.impact" if impact else op,
                      scope=["kit", "1000"] if impact else "kit", **args)
        assert data["scanned"]["filesRead"] == (1003 if impact else 3), data
        evidence = data["evidence"]
        nodes = [(n["path"], n["qualifiedName"]) for n in evidence["nodes"]]
        assert nodes[0] == (args["file"], args["target"]) and len(nodes) == 2, evidence
        assert not evidence["ambiguous"] and not evidence["unresolved"], evidence
        edge, = evidence["edges"]
        assert (nodes[edge["caller"]], nodes[edge["callee"]], edge["spelling"]) == (
            (TEST, "test_run"), (API, "run"), "run"), evidence
        if impact:
            assert evidence["affectedFiles"] == [API, TEST]
            assert [(r["node"], r["hops"], r["edgePath"]) for r in evidence["impact"]] == [
                (0, 0, []), (1, 1, [0])]
        if op == "tests":
            test, = evidence["tests"]
            assert nodes[test["node"]] == (TEST, "test_run") and test["edgePath"] == [0]

    def repository(self, c):
        scope = ("poly", "kit", "1000")[self.rounds["repository"] % 3]
        result = c.plan("repository_map", scope=scope, maxFiles=1000)
        inv = result["evidence"]["inventory"]
        expected = {"poly": (16, 43, 16), "kit": (5, 5, 3), "1000": (1000, 998, 0)}
        assert (inv["files"], inv["declarations"], inv["importCount"]) == expected[scope], inv
        assert inv["files"] == result["scanned"]["filesRead"] == result["scanned"]["treeBuilds"]
        if scope == "poly":
            assert [r["language"] for r in inv["languages"]] == sorted(FIXTURES)
        if scope == "kit":
            assert [(r["path"], r["importers"]) for r in inv["frequentlyReferenced"]] == [
                ("kit/a.ts", 1), (API, 1), ("kit/b.ts", 1)]
            assert c.plan("repository_map", scope=scope, maxFiles=1000) == result
        deps = c.plan("dependencies", file="kit/a.ts", scope="kit", depth=2)["evidence"]
        assert [(r["source"], r["destination"]) for r in deps["imports"]] == [
            ("kit/a.ts", "kit/b.ts"), ("kit/b.ts", "kit/a.ts")]

    def scan(self, c):
        n = SIZES[self.rounds["scan"] % len(SIZES)]
        spec = params(corpus_queries(2), paths=[str(n), f"{n}/0", str(n)], **c.workspace)
        data = c.call(spec, f"batch_search.{n}")
        items = complete(data)
        assert [(item["id"], captures(item)) for item in items] == [
            (str(i), [(f"{n}/0/{i}.py", f"hit{i}")]) for i in range(2)]
        assert data["stats"] == dict(filesVisited=n, filesRead=n, filesParsed=n, treeBuilds=n, queryExecutions=2 * n)
        self.counts[f"scan{n}"] += 1

    def analysis(self, c):
        languages = c.call(dict(name="languages", arguments={}))["languages"]
        assert sorted(row["id"] for row in languages) == sorted(FIXTURES)
        node = c.plan("node_at", file=API, startByte=4, maxTextBytes=12)["evidence"]["node"]
        assert (node["type"], node["text"], node["range"]) == ("identifier", "run", span(FUNCTION, "run"))
        totals = c.plan("metrics", file=API)["evidence"]["totals"]
        assert totals["codeLines"] == totals["functions"] == totals["maxComplexity"] == 1
        tree = c.call(dict(name="syntax_tree", arguments=dict(language="python", path=API, **c.workspace)))
        assert not tree["hasSyntaxErrors"] and tree["nodes"][1]["type"] == "function_definition"
        validation = c.call(dict(name="query_validate", arguments=dict(
            language="python", query="(identifier) @name", explain=True)))
        assert validation["valid"] and validation["explanation"]["captureCount"] == 1

    def edits(self, c):
        def verify(expected):
            item, = c.plan("definitions", scope="mutable", language="python", kinds=["function"])["evidence"]["items"]
            assert [(m["path"], m["name"]) for m in item["matches"]] == [("mutable/keep.py", "keep"), *expected]

        path = write(c.root, "mutable/live.py", "def previous(): pass\n")
        verify([("mutable/live.py", "previous")])
        marker = f"next_{self.rng.getrandbits(64):016x}"
        path.write_bytes(f"def {marker}(): pass\n".encode())
        verify([("mutable/live.py", marker)])
        path = path.rename(path.with_name("moved.py"))
        verify([("mutable/moved.py", marker)])
        path.unlink()
        verify([])

    def projects(self, c):
        east, west = (c.register(c.root.parent / name) for name in ("east", "west"))
        assert east != west
        old = search(path="same.py", workspaceId=east)
        assert captures(c.call(old)) == [("same.py", "east")]
        assert c.call(release_params(east)) == {"released": True}
        stale = c.start(old, "releasedWorkspace")
        reply = c.read()
        assert reply["id"] == stale
        check_invalid_workspace(reply["result"])
        assert captures(c.call(search(path="same.py", workspaceId=west))) == [("same.py", "west")]
        assert c.call(release_params(west)) == {"released": True}

    def recovery(self, c):
        limited = c.plan("repository_map", status="partial", scope="kit", maxFiles=1, label="map.limited")
        assert limited["limitsReached"] == ["maxFiles"] and limited["scanned"]["filesRead"] == 1
        expired = c.plan("metrics", status="failed", language="python", scope="1000",
                         deadlineMs=1, label="metrics.deadline")
        assert expired["limitsReached"] == ["deadlineMs"], expired
        self.counts["deadline"] += 1

        # A short request should progress during the expensive scan. Cancellation races
        # publication, so accept a complete correct graph if it has already won the race.
        heavy = c.start(c.symbol("callers", file=API, target="run", scope=["kit", "1000"], maxFiles=1024),
                        "callers.raced")
        short = c.start(search(source="responsive"), "interactive")
        reply = c.read()
        if reply["id"] == heavy:
            check_caller(content(reply))
            reply = c.read()
        assert reply["id"] == short, reply
        result = content(reply)
        hit, = result["matches"]
        assert not result["incomplete"] and hit["captures"][0]["text"] == "responsive", result
        recovery_start = time.monotonic()
        cancel(c.send, heavy)
        # A ping can overtake cleanup. Reacquiring the single graph slot proves recovery.
        for delay in (0, 0.002, 0.01, 0.05, 0.25, 1):
            if delay:
                time.sleep(delay)
            probe = c.start(c.symbol("callers", file=API, target="run", scope="kit"), "callers")
            reply = c.read()
            if reply["id"] == heavy:
                check_caller(content(reply))
                reply = c.read()
            assert reply["id"] == probe
            if "error" not in reply:
                check_caller(content(reply))
                break
            assert reply["error"] == {"code": -32001, "message": "Call graph already at capacity"}, reply
        else:
            raise AssertionError("Graph slot remained occupied after cancellation")
        c.observe("recovery", recovery_start)
        self.counts["graphCancelled" if c.pending.pop(heavy, None) else "graphCompletedBeforeCancel"] += 1
        self.counts["recovered"] += 1


def check_caller(data):
    assert data["status"] == "complete", data
    evidence = data["evidence"]
    assert [(n["path"], n["qualifiedName"]) for n in evidence["nodes"]] == [(API, "run"), (TEST, "test_run")]
    edge, = evidence["edges"]
    assert (edge["caller"], edge["callee"], edge["spelling"]) == (1, 0, "run")

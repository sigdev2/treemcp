"""Check the soak runner's pacing, measurements and rejection of corrupted evidence."""

from collections import Counter
import json
import os
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from soak_metrics import MIB, Process, Timings, percentiles
from soak_report import hourly, validate
from soak_workload import MAX_ROUND_IDS, SESSION_LIMIT, SIZES, WEIGHTS, pace


class SoakChecks(unittest.TestCase):
    def test_five_hour_budget(self):
        for burst in range(1, MAX_ROUND_IDS + 1):
            last = 2
            while pace(18000, last) < 18000:
                self.assertLessEqual(last + MAX_ROUND_IDS, SESSION_LIMIT)
                self.assertGreater(pace(18000, last + burst), pace(18000, last))
                last += burst
            self.assertLessEqual(last, SESSION_LIMIT)
            self.assertGreaterEqual(last, SESSION_LIMIT - MAX_ROUND_IDS)

    def test_individual_observations(self):
        timings = Timings()
        timings.window["a"].update({1000: 94, 9000: 5})
        self.assertEqual(timings.sample()["a"]["count"], 99)
        timings.window["a"][20000] = 1
        self.assertEqual(timings.sample()["a"]["p50Ms"], 20)
        self.assertEqual(percentiles(timings.total["a"]),
                         dict(count=100, p50Ms=1, p95Ms=9, p99Ms=9, maxMs=20))

    def test_hourly_windows(self):
        samples = [dict(seconds=t, rounds=n, cpuPercent=c, rssBytes=MIB)
                   for t, n, c in [(900, 450, 40), (3600, 3600, 80), (7200, 10800, 120)]]
        self.assertEqual(list(hourly(samples)), [(3600, 1, 70, 1), (3600, 2, 120, 1)])

    def test_resource_limits_and_trend(self):
        start = time.monotonic()
        process = Process(os.getpid(), start, 60)
        threads = process.initial_threads
        for i in range(4):
            now = start + i * 1800
            process.check(now, (20 + i) * MIB, threads)
            sample = process.sample(now + 1, (20 + i) * MIB, threads)
            if i < 3:
                self.assertIsNone(sample["sessionRssMiBPerHour"])
        self.assertEqual(sample["sessionRssMiBPerHour"], 2)
        self.assertEqual(sample["sessionRssDeltaBytes"], 2 * MIB)
        with self.assertRaises(RuntimeError):
            process.check(now, MIB, threads + 5)
        process.fds = lambda: process.initial_fds + 9
        with self.assertRaises(RuntimeError):
            process.check(now, MIB, threads)

    def test_live_evidence(self):
        for profile in ("mixed", "classic", "long-session"):
            trace = directory / f"soak-{profile}.jsonl"
            events = [json.loads(line) for line in trace.read_text().splitlines()]
            start, end = events[0], events[-1]
            args = profile, start["durationSeconds"], start["revision"]
            validate(events, *args)
            if profile == "classic":
                self.assertEqual(end["scenarios"], {"classic": end["rounds"]})
            else:
                blocks, remainder = divmod(end["rounds"], sum(WEIGHTS.values()))
                self.assertGreaterEqual(blocks, 1)
                extra = Counter(end["scenarios"])
                for key, weight in WEIGHTS.items():
                    extra[key] -= blocks * weight
                    self.assertTrue(0 <= extra[key] <= weight)
                self.assertEqual(extra.total(), remainder)
                self.assertEqual(sum(k.startswith("grammar.") for k in end["counts"]), 16)
                for size in SIZES:
                    self.assertGreater(end["operations"][f"batch_search.{size}"]["count"], 0)
                for name in ("grammar.cpp", "scan10000"):
                    for first in (1, len(events) - 3):
                        bad = events.copy()
                        for index in range(first, len(events)):
                            if "counts" in events[index]:
                                counts = events[index]["counts"].copy()
                                counts.pop(name, None)
                                bad[index] = dict(events[index], counts=counts)
                        with self.subTest(profile=profile, missing=name, first=first), self.assertRaises(ValueError):
                            validate(bad, *args)
                for op in ("definitions", "references", "outline", "source", "tests", "callers.impact",
                           "callees", "repository_map", "dependencies", "metrics", "node_at", "syntax_tree",
                           "query_validate", "languages", "release_workspace", "interactive", "recovery"):
                    self.assertGreater(end["operations"][op]["count"], 0)
            for index, changes in [(0, dict(revision="different")), (-1, dict(passed=False)),
                                   (-2, dict(exitCode=1)), (-2, dict(pid=-1)), (1, dict(rounds=0)),
                                   (1, dict(roundMaxMs=45001)), (1, dict(lastId=16385)),
                                   (1, dict(peakBytes=10**12)), (1, dict(sessionMaxFds=1000)),
                                   (1, dict(sessionMaxThreads=1000)), (-1, dict(cleanShutdowns=0))]:
                bad = events.copy()
                bad[index] = dict(bad[index], **changes)
                with self.subTest(profile=profile, mutation=changes), self.assertRaises(ValueError):
                    validate(bad, *args)
            if len([event for event in events if event["event"] == "sample"]) > 1:
                bad = events.copy()
                bad[1] = dict(events[1], counts=dict(events[1]["counts"], batch=end["counts"]["batch"] + 1))
                with self.assertRaisesRegex(ValueError, "cumulative counts"):
                    validate(bad, *args)
            for bad in (events[:-1], events[:-2] + [end], events[:1] + events[2:]):
                with self.assertRaises(ValueError):
                    validate(bad, *args)


if __name__ == "__main__":
    directory = Path(sys.argv.pop(1))
    unittest.main()

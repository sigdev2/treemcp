"""Validate soak evidence and write a Markdown job summary."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from soak_metrics import MIB

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from soak_workload import FIXTURES, SIZES, WEIGHTS


def validate(events, profile, seconds, revision):
    start, *body, end = events
    if end.get("event") != "end" or end.get("passed") is not True:
        raise ValueError(f"No successful end event. Last scenario {end.get('scenario', 'unknown')}.")
    if (start["event"], start["profile"], start["durationSeconds"], start["revision"]) != (
            "start", profile, seconds, revision):
        raise ValueError("Profile, duration or commit mismatch")
    samples = []
    observed = Counter()
    closed = rounds = elapsed = last_id = peak = 0
    pid = None
    for row in body:
        if row["session"] != closed + 1 or (pid is not None and row["pid"] != pid):
            raise ValueError("Session or PID mismatch")
        if row["event"] == "shutdown":
            if pid is None or row["exitCode"] != 0 or row["lastId"] != last_id:
                raise ValueError("Missing progress or unclean shutdown")
            closed += 1
            pid = None
            last_id = 0
            continue
        if row["event"] != "sample" or not (rounds < row["rounds"] and elapsed < row["seconds"]):
            raise ValueError("Missing progress")
        if not last_id < row["lastId"] <= 16384 or row["roundMaxMs"] > 45000:
            raise ValueError("Session ID or round deadline exceeded")
        ceiling = end["baselineBytes"] + start["growthLimitMiB"] * MIB
        if not max(peak, row["rssBytes"]) <= row["peakBytes"] <= ceiling:
            raise ValueError("Invalid RSS series or memory limit exceeded")
        if not (row["fileDescriptors"] <= row["sessionMaxFds"] <= row["initialFds"] + start["fdHeadroom"] and
                row["threads"] <= row["sessionMaxThreads"] <= row["initialThreads"] + start["threadHeadroom"]):
            raise ValueError("Descriptor or thread limit exceeded")
        if row["seconds"] >= start["warmupSeconds"] and row["baselineBytes"] != end["baselineBytes"]:
            raise ValueError("Warm-up baseline changed")
        if row["operations"]["round"]["count"] != row["rounds"] - rounds:
            raise ValueError("Round count mismatch")
        for key in ("scenarios", "counts"):
            current = row[key]
            previous = samples[-1][key] if samples else {}
            if (any(type(value) is not int or value < 0 for value in current.values()) or
                    any(current.get(name, -1) < value for name, value in previous.items())):
                raise ValueError(f"Invalid cumulative {key}")
        if sum(row["scenarios"].values()) != row["rounds"]:
            raise ValueError("Scenario count mismatch")
        observed.update({name: stats["count"] for name, stats in row["operations"].items()})
        samples.append(row)
        rounds, elapsed, pid, last_id, peak = (row[k] for k in ("rounds", "seconds", "pid", "lastId", "peakBytes"))
    if (not samples or pid is not None or closed != end["cleanShutdowns"] or
            (profile == "long-session" and closed != 1) or not seconds <= elapsed <= end["seconds"] or
            end["rounds"] != rounds or end["operations"]["round"]["count"] != rounds or
            peak != end["peakBytes"] or samples[-1]["counts"] != end["counts"] or
            samples[-1]["scenarios"] != end["scenarios"] or sum(end["scenarios"].values()) != rounds or
            observed != {name: stats["count"] for name, stats in end["operations"].items()}):
        raise ValueError("Incomplete duration, sessions or final counters")
    counts = Counter(end["counts"])
    scenarios = end["scenarios"]
    expected = {"classic"} if profile == "classic" else set(WEIGHTS)
    if scenarios.keys() != expected or not all(scenarios.values()):
        raise ValueError("Missing or unexpected scenarios")
    classic = end["scenarios"]["classic"]
    if (counts["batch"] + counts["overload"] != 2 * classic or counts["editSearch"] != classic or
            counts["cancelled"] + counts["completedBeforeCancel"] != classic or
            not counts["overload"] or not counts["cancelled"]):
        raise ValueError("Concurrent search counters disagree")
    if profile != "classic":
        # Each scan rotates sizes. Every three symbol rounds visit each grammar once.
        for key, series, period in (("scan", SIZES, len(SIZES)), ("symbols", FIXTURES, 3)):
            cycles, extra = divmod(scenarios[key], period)
            for i, item in enumerate(series):
                name = f"scan{item}" if key == "scan" else f"grammar.{item}"
                if not counts[name] or counts[name] != cycles + (i % period < extra):
                    raise ValueError(f"Missing or inconsistent coverage for {name}")
        recovery = end["scenarios"]["recovery"]
        if (not counts["graphCancelled"] or counts["graphCancelled"] + counts["graphCompletedBeforeCancel"] != recovery
                or counts["deadline"] != recovery or counts["recovered"] != recovery):
            raise ValueError("Graph recovery counters disagree")
    return samples


def hourly(samples):
    # The runner requests a sample on the first completed round at each hour.
    start = rounds = cpu = 0
    boundary = 3600
    previous = 0
    for sample in samples:
        now = sample["seconds"]
        cpu += sample["cpuPercent"] * (now - previous)
        previous = now
        if now < boundary and sample is not samples[-1]:
            continue
        duration = now - start
        yield (duration, (sample["rounds"] - rounds) / duration, cpu / duration, sample["rssBytes"] / MIB)
        start, rounds, cpu = now, sample["rounds"], 0
        boundary += 3600


def report(events, profile, seconds, revision):
    samples = validate(events, profile, seconds, revision)
    start, end = events[0], events[-1]
    baseline = end["baselineBytes"] / MIB
    peak = end["peakBytes"] / MIB
    print(f"## Search soak passed · {profile}")
    print(f"\nCommit `{revision}` · {end['seconds']:,.2f} s · {end['rounds']:,} rounds · "
          f"{end['cleanShutdowns']} clean shutdown{'s' if end['cleanShutdowns'] != 1 else ''} · {len(samples)} samples")
    print(f"\nPeak RSS grew from {baseline:.2f} to {peak:.2f} MiB "
          f"(+{peak-baseline:.2f} of {start['growthLimitMiB']} MiB allowed). "
          f"Observed up to {max(s['sessionMaxFds'] for s in samples)} descriptors and "
          f"{max(s['sessionMaxThreads'] for s in samples)} threads.")
    drifts = [s["sessionRssDeltaBytes"] / MIB for s in samples if s["sessionRssDeltaBytes"] is not None]
    if drifts:
        print(f"\nWithin processes after {start['sessionWarmupSeconds']} s of warm-up, RSS changes ranged from "
              f"{min(drifts):+.2f} to {max(drifts):+.2f} MiB.")
    if profile == "long-session":
        slope = samples[-1]["sessionRssMiBPerHour"]
        print(f"\nOne paced process used {samples[-1]['lastId']:,} of 16,384 request IDs.")
        if slope is not None:
            print(f"\nFitted RSS trend after warm-up was {slope:+.3f} MiB/hour.")
    print("\n| Hour | Seconds | Rounds/s | Mean CPU¹ | Final RSS (MiB) |\n|---:|---:|---:|---:|---:|")
    hours = list(hourly(samples))
    for i, (duration, rate, cpu, rss) in enumerate(hours, 1):
        print(f"| {i} | {duration:.1f} | {rate:.2f} | {cpu:.1f}% | {rss:.2f} |")
    print("\n¹ Server process only. 100% corresponds to one core. Latencies exclude pacing sleeps.")
    if len(hours) >= 2:
        change = 100 * (hours[-1][1] / hours[0][1] - 1)
        print(f"\nThroughput changed by {change:+.2f}% from the first to the last interval.")
    print("\n| Operation | Count | P50 ms | P95 ms | P99 ms | Max ms |\n|---|---:|---:|---:|---:|---:|")
    for name, row in sorted(end["operations"].items()):
        print(f"| {name} | {row['count']:,} | {row['p50Ms']:.3f} | {row['p95Ms']:.3f} | "
              f"{row['p99Ms']:.3f} | {row['maxMs']:.3f} |")
    print("\n| Scenario | Rounds |\n|---|---:|")
    for name, count in sorted(end["scenarios"].items()):
        print(f"| {name} | {count:,} |")
    print("\n| Check | Count |\n|---|---:|")
    for name, count in sorted(end["counts"].items()):
        print(f"| {name} | {count:,} |")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        events = [json.loads(line) for line in args.trace.read_text(encoding="utf-8").splitlines()]
        report(events, args.profile, args.seconds, args.revision)
    except (OSError, KeyError, ValueError, TypeError) as error:
        print("## Search soak failed or evidence is incomplete\n\nSee the workload log and JSONL artifact.")
        print(error, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Run a Linux Release search soak and stream JSONL evidence."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from check_workspace import wire_session
from soak_metrics import FD_HEADROOM, MIB, THREAD_HEADROOM, Process, Timings, percentiles
from soak_workload import Client, MAX_ROUND_IDS, SESSION_LIMIT, Workload, pace, prepare


def run(args, directory, record):
    program = args.program.resolve()
    classic = args.profile == "classic"
    single = args.profile == "long-session"
    root = directory if classic else directory / "primary"
    options = () if classic else ("--workspace-mode", "multi-project")
    workload = Workload(classic, args.seed)
    timings = Timings()
    # Fast runners may rotate in under a minute. Measure within-process drift
    # separately from the original run-wide warm-up and high-water limit.
    session_warmup = args.warmup if single else min(args.warmup, 5)
    prepare(root, classic)
    record("start", profile=args.profile, binary=str(program), sha256=hashlib.sha256(program.read_bytes()).hexdigest(),
           revision=args.revision, seed=args.seed, durationSeconds=args.seconds, warmupSeconds=args.warmup,
           sessionWarmupSeconds=session_warmup, growthLimitMiB=args.growth_mib,
           fdHeadroom=FD_HEADROOM, threadHeadroom=THREAD_HEADROOM, workers=4,
           utc=datetime.now(timezone.utc).isoformat())
    started = last_sample = time.monotonic()
    next_hour = 3600
    baseline = None
    peak = rounds = sessions = 0
    child = None

    def connected(process):
        nonlocal child
        child = process

    def stalled(*_):
        if child is not None and child.poll() is None:
            child.kill()
        raise TimeoutError("No completed workload round within 45 seconds")

    signal.signal(signal.SIGALRM, stalled)
    try:
        while True:
            sessions += 1
            signal.alarm(45)
            with wire_session(program, directory, "--workers", "4", *options, process=connected) as connection:
                client = Client(connection, root, timings.observe, classic)
                if single:
                    # Guarantee the full requested lifetime after the MCP handshake.
                    started = last_sample = time.monotonic()
                process = Process(child.pid, time.monotonic(), session_warmup)
                while True:
                    tick = time.monotonic()
                    workload.run_round(client)
                    timings.observe("round", tick)
                    rounds += 1
                    signal.alarm(45)
                    if single:
                        delay = started + pace(args.seconds, client.last_id) - time.monotonic()
                        if delay > 0:
                            time.sleep(delay)
                        signal.alarm(45)
                    now = time.monotonic()
                    elapsed = now - started
                    rss, high_water, threads = process.status()
                    peak = max(peak, high_water)
                    if baseline is None and elapsed >= args.warmup:
                        baseline = peak
                    rotate = client.last_id + (5 if classic else MAX_ROUND_IDS) > SESSION_LIMIT
                    done = elapsed >= args.seconds
                    sample = now - last_sample >= args.interval or elapsed >= next_hour or done or rotate
                    if sample or now >= process.next_check:
                        process.check(now, rss, threads)
                    if sample:
                        operations = timings.sample()
                        record("sample", seconds=elapsed, rounds=rounds, session=sessions, pid=child.pid,
                               lastId=client.last_id, counts=dict(workload.counts), scenarios=dict(workload.rounds),
                               peakBytes=peak, baselineBytes=baseline, **process.sample(now, rss, threads),
                               roundP95Ms=operations["round"]["p95Ms"], roundMaxMs=operations["round"]["maxMs"],
                               operations=operations)
                        last_sample = now
                        if elapsed >= next_hour:
                            next_hour += 3600
                    if baseline is not None and peak > baseline + args.growth_mib * MIB:
                        raise RuntimeError(f"Peak RSS {peak} exceeds warm-up baseline {baseline} "
                                           f"+ {args.growth_mib} MiB")
                    if done or rotate:
                        break
            record("shutdown", session=sessions, pid=child.pid, exitCode=child.returncode, lastId=client.last_id)
            if done:
                break
            if single:
                raise RuntimeError("Session request budget exhausted before the requested duration")
        workload.verify()
        assert baseline is not None and rounds >= 2 and (not single or sessions == 1)
        record("end", passed=True, seconds=time.monotonic() - started, rounds=rounds,
               counts=dict(workload.counts), scenarios=dict(workload.rounds), peakBytes=peak,
               baselineBytes=baseline, cleanShutdowns=sessions,
               operations={key: percentiles(hist) for key, hist in timings.total.items()})
    except BaseException as error:
        record("end", passed=False, seconds=time.monotonic() - started, rounds=rounds,
               counts=dict(workload.counts), peakBytes=peak, scenario=workload.current, error=repr(error)[:2000],
               exitCode=child.poll() if child else None)
        raise
    finally:
        signal.alarm(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("--profile", choices=("classic", "mixed", "long-session"), default="mixed")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--seconds", type=int, default=18_000)
    parser.add_argument("--warmup", type=int, default=60)
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7303)
    parser.add_argument("--growth-mib", type=int, default=64)
    args = parser.parse_args()
    if sys.platform != "linux" or not 0 < args.warmup < args.seconds or min(args.interval, args.growth_mib) <= 0:
        parser.error("requires Linux, 0 < warmup < seconds and positive interval and growth limit")
    with args.output.open("x", encoding="utf-8", buffering=1) as report, tempfile.TemporaryDirectory() as temp:
        def record(event, **fields):
            line = json.dumps(dict(event=event, **fields))
            print(line, file=report)
            print(line, flush=True)
        run(args, Path(temp), record)


if __name__ == "__main__":
    main()

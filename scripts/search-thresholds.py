#!/usr/bin/env python3
"""Calibrate search regression limits from paired runs and check a fresh report."""

import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def paired_metrics(report):
    reference, candidate = report["binaries"]
    if not all(binary.get("cliStartup") for binary in (reference, candidate)):
        raise ValueError("incomplete benchmark report")
    environment = report["metadata"].get("environment")
    if not isinstance(environment, dict) or not environment or not report["cases"]:
        raise ValueError("expected recorded environment and measured cases")
    setup = {key: report[key] for key in ("platform", "machine", "logicalCpus", "cache", "corpusVersion",
                                          "corpusSha256", "warmups", "repeats", "tailRepeats", "batchBuffers")}
    setup.update(environment=environment, referenceSha256=reference["sha256"],
                 requests={case: group["requests"] for case, group in report["cases"].items()})
    pairs = {}
    for case, group in report["cases"].items():
        tail = case.endswith(".tail")
        count = report["tailRepeats" if tail else "repeats"]
        if count < (40 if tail else 1) or not group["configurations"]:
            raise ValueError(f"{case}: missing measurement series")
        for config in group["configurations"]:
            samples = config["samples"]
            if len(samples) != count or config["binary"] not in (0, 1):
                raise ValueError(f"{case}: incomplete or unexpected configuration")
            for sample in samples:
                if not positive(sample["elapsedNs"]) or not positive(sample["peakResidentBytes"]):
                    raise ValueError(f"{case}: invalid measurement")
                if case == "mixed.tail":
                    # The cancelled competing request has no recorded reply.
                    replies = sample["replyNs"]
                    if not isinstance(replies, list) or len(replies) != 2 or not all(map(positive, replies)):
                        raise ValueError(f"{case}: invalid reply measurements")
            elapsed = [sample["elapsedNs"] for sample in samples]
            metrics = {"medianNs": statistics.median(elapsed)}
            if tail:
                name = "shortP95Ns" if case == "mixed.tail" else "elapsedP95Ns"
                times = [sample["replyNs"][-1] for sample in samples] if case == "mixed.tail" else elapsed
                metrics[name] = sorted(times)[math.ceil(0.95 * count) - 1]
            metrics["peakResidentBytes"] = max(sample["peakResidentBytes"] for sample in samples)
            for metric, value in metrics.items():
                key = f"{case}/{config['workers']}/{metric}"
                pair = pairs.setdefault(key, [None, None])
                if pair[config["binary"]] is not None or not math.isfinite(value) or value <= 0:
                    raise ValueError(f"{key}: duplicate or invalid measurement")
                pair[config["binary"]] = value
    if any(None in pair for pair in pairs.values()):
        raise ValueError("missing reference or candidate measurements")
    return setup, pairs


def calibrate(paths):
    if len(paths) < 3:
        raise ValueError("supply at least three independent same-binary reports")
    sources = {}
    spread = {}
    setup = None
    for path in paths:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in sources:
            raise ValueError("duplicate calibration report")
        sources[digest] = path.name
        report = json.loads(raw)
        current, pairs = paired_metrics(report)
        if report["binaries"][1]["sha256"] != current["referenceSha256"]:
            raise ValueError("calibration requires identical binaries in both slots")
        if setup is not None and (current != setup or pairs.keys() != spread.keys()):
            raise ValueError("calibration setup or measured configurations differ")
        setup = current
        for key, (a, b) in pairs.items():
            spread.setdefault(key, []).append(Fraction(max(a, b)) / Fraction(min(a, b)))
    return {"setup": setup, "sourceReports": sources,
            "limits": {key: {"observedRatios": [float(ratio) for ratio in ratios],
                             "maxRatio": math.ceil(max(ratios) * 110) / 100}
                       for key, ratios in spread.items()}}


def check(policy, report):
    setup, pairs = paired_metrics(report)
    limits = policy["limits"]
    if setup != policy["setup"] or pairs.keys() != limits.keys():
        raise ValueError("reference binary, environment, workload or sampling settings differ from calibration")
    failures = []
    for key, (reference, candidate) in pairs.items():
        limit = limits[key]["maxRatio"]
        if not math.isfinite(limit) or limit < 1:
            raise ValueError(f"{key}: invalid limit")
        ratio = candidate / reference
        if ratio > limit:
            failures.append(f"{key}: {ratio:.3f} exceeds {limit:.2f} ({candidate:g} / {reference:g})")
    return failures


def measure_release(args, policy):
    setup = policy["setup"]
    metadata = json.loads(args.metadata.read_text(encoding="utf-8-sig"))
    if not isinstance(metadata, dict) or not re.fullmatch("[0-9a-f]{40}", metadata.get("candidateRevision", "")):
        raise ValueError("supply the full candidateRevision in the metadata")
    environment = metadata["environment"]
    if environment != setup["environment"]:
        raise ValueError("environment differs from calibration")
    if "tempDir" in environment and Path(environment["tempDir"]) != Path(tempfile.gettempdir()):
        raise ValueError("benchmark temporary directory differs from calibration")
    if hashlib.sha256(args.reference.read_bytes()).hexdigest() != setup["referenceSha256"]:
        raise ValueError("reference executable differs from calibration")
    if not args.candidate.is_file():
        raise ValueError("missing candidate executable")
    if len(policy["limits"]) != 44 or len(policy["sourceReports"]) < 3:
        raise ValueError("expected the full release calibration")

    args.output.mkdir()
    driver = [sys.executable, "-B", Path(__file__).with_name("benchmark-search.py"),
              "--binary", args.reference, "--binary", args.candidate,
              "--metadata", args.metadata, "--resources"]
    if sys.platform == "win32":
        # In-process warmups cannot reset a first launch's peak working set.
        subprocess.run([*driver, "--workers", "1", "--case", "1000.sequential",
                        "--warmups", "0", "--repeats", "1",
                        "--output", args.output / "warmup.json"], check=True)
    report = args.output / "candidate.json"
    subprocess.run([*driver, "--workers", "1", "2", "4", "8", "--warmups", "2",
                    "--repeats", "7", "--tail-repeats", "40", "--tail-case", "mixed",
                    "--case", "1000.sequential", "--case", "1000.concurrent",
                    "--case", "1000.batch-many", "--case", "large.single",
                    "--output", report], check=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit = commands.add_parser("calibrate", help="derive per-case, per-worker limits")
    fit.add_argument("reports", nargs="+", type=Path)
    fit.add_argument("--output", type=Path, required=True)
    test = commands.add_parser("check", help="compare a completed benchmark report with frozen limits")
    test.add_argument("policy", type=Path)
    test.add_argument("report", type=Path)
    release = commands.add_parser("release", help="measure a local Release candidate and check frozen limits")
    release.add_argument("policy", type=Path)
    release.add_argument("--reference", type=Path, required=True)
    release.add_argument("--candidate", type=Path, required=True)
    release.add_argument("--metadata", type=Path, required=True)
    release.add_argument("--output", type=Path, required=True, help="New directory for the benchmark reports")
    args = parser.parse_args()
    try:
        if args.command == "calibrate":
            policy = calibrate(args.reports)
            args.output.write_text(json.dumps(policy, indent=2) + "\n", encoding="utf-8")
        else:
            policy_bytes = args.policy.read_bytes()
            policy = json.loads(policy_bytes)
            report = measure_release(args, policy) if args.command == "release" else args.report
            raw = report.read_bytes()
            if hashlib.sha256(raw).hexdigest() in policy["sourceReports"]:
                raise ValueError("supply a fresh comparison outside the calibration series")
            data = json.loads(raw)
            failures = check(policy, data)
            if args.command == "release":
                verdict = {"candidateRevision": data["metadata"]["candidateRevision"],
                           "policySha256": hashlib.sha256(policy_bytes).hexdigest(),
                           "reportSha256": hashlib.sha256(raw).hexdigest(),
                           "limitsChecked": len(policy["limits"]), "passed": not failures, "failures": failures}
                (args.output / "verdict.json").write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
            if failures:
                print("\n".join(failures))
                return 1
            print(f"Passed {len(policy['limits'])} calibrated limits")
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

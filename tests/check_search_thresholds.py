"""Verify search calibration and the gate's exit codes through the scripts' CLIs."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/search-thresholds.py"


def run(expected, *args, script=SCRIPT):
    proc = subprocess.run([sys.executable, "-B", script, *args], text=True, capture_output=True)
    assert proc.returncode == expected, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout + proc.stderr


def release_checks(root, report):
    # Exercise the release command without timing a busy CI host.
    script = root / SCRIPT.name
    shutil.copyfile(SCRIPT, script)
    (root / "benchmark-search.py").write_text("""
import sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index("--output") + 1])
assert "--resources" in sys.argv
if out.name == "candidate.json":
    assert sys.argv.count("--case") == 4 and "--tail-case" in sys.argv
    if sys.platform == "win32":
        assert (out.parent / "warmup.json").is_file()
out.write_bytes((out.parent.parent / "fixture.json").read_bytes())
""")
    reference = root / "reference"
    reference.write_bytes(b"reference")
    candidate = root / "candidate"
    candidate.write_bytes(b"candidate")
    for binary in report["binaries"]:
        binary["sha256"] = hashlib.sha256(reference.read_bytes()).hexdigest()
    cases = report["cases"]
    configs = cases["mixed.tail"]["configurations"]
    for case in ("1000.sequential", "1000.concurrent", "1000.batch-many", "large.single", "mixed.tail"):
        count = 40 if case.endswith(".tail") else 7
        cases[case] = {"requests": [case], "configurations": [
            dict(c, workers=w, samples=c["samples"][:count]) for w in (1, 2, 4, 8) for c in configs]}
    inputs = []
    for i in range(3):
        path = root / f"release-aa{i}.json"
        path.write_text(json.dumps(dict(report, run=i)))
        inputs.append(path)
    limits = root / "release-limits.json"
    run(0, "calibrate", *inputs, "--output", limits)
    report["binaries"][1]["sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    metadata = root / "metadata.json"
    metadata.write_text(json.dumps(report["metadata"]))
    args = ["release", limits, "--reference", reference, "--candidate", candidate, "--metadata", metadata, "--output"]
    assert "candidateRevision" in run(2, *args, root / "ok", script=script)
    report["metadata"]["candidateRevision"] = "a" * 40
    metadata.write_text(json.dumps(dict(report["metadata"], environment={"runner": "other"})))
    assert "environment differs" in run(2, *args, root / "ok", script=script)
    metadata.write_text(json.dumps(report["metadata"]))
    fixture = root / "fixture.json"
    # An aborted measurement is invalid and must never produce a passing verdict.
    run(2, *args, root / "aborted", script=script)
    assert not (root / "aborted" / "verdict.json").exists()
    fixture.write_text(json.dumps(report))
    assert "Passed 44" in run(0, *args, root / "ok", script=script)
    run(2, *args, root / "ok", script=script)
    configs[0]["samples"][0]["peakResidentBytes"] *= 2
    fixture.write_text(json.dumps(report))
    run(1, *args, root / "slow", script=script)
    for name in ("ok", "slow"):
        output = root / name
        verdict = json.loads((output / "verdict.json").read_bytes())
        assert verdict["passed"] == (name == "ok") and verdict["limitsChecked"] == 44
        assert verdict["reportSha256"] == hashlib.sha256((output / "candidate.json").read_bytes()).hexdigest()
        assert verdict["policySha256"] == hashlib.sha256(limits.read_bytes()).hexdigest()
    reference.write_bytes(b"changed")
    assert "reference executable" in run(2, *args, root / "changed", script=script)


def main(root):
    samples = [{"elapsedNs": 300, "replyNs": [200, 100], "peakResidentBytes": 500} for _ in range(40)]
    configs = [{"workers": 4, "binary": index, "samples": [s.copy() for s in samples]} for index in (1, 0)]
    binary = {"sha256": "reference", "cliStartup": {"samplesNs": [1]}}
    report = {"binaries": [binary.copy(), binary.copy()], "platform": "test", "machine": "test",
              "logicalCpus": 4, "cache": "warm", "corpusVersion": 1, "corpusSha256": {"fixture": "hash"},
              "warmups": 2, "repeats": 7, "tailRepeats": 40, "batchBuffers": None,
              "metadata": {"environment": {"runner": "fixture"}},
              "cases": {"mixed.tail": {"configurations": configs, "requests": ["fixture"]}}}
    release_checks(root, deepcopy(report))
    inputs = []
    for i in range(3):
        # A slower reference in one run must contribute to the two-sided noise estimate.
        for sample in configs[1]["samples"]:
            sample["elapsedNs"] = 330 if i == 1 else 300
        report["run"] = i
        path = root / f"aa{i}.json"
        path.write_text(json.dumps(report))
        inputs.append(path)
    policy = root / "limits.json"
    run(0, "calibrate", *inputs, "--output", policy)
    limits = json.loads(policy.read_text())["limits"]
    assert limits["mixed.tail/4/medianNs"]["observedRatios"] == [1, 1.1, 1]
    assert limits["mixed.tail/4/medianNs"]["maxRatio"] == 1.21
    assert limits["mixed.tail/4/shortP95Ns"]["maxRatio"] == 1.1
    assert "duplicate" in run(2, "calibrate", inputs[0], inputs[0], inputs[2], "--output", policy)
    assert "fresh" in run(2, "check", policy, inputs[0])

    candidate = root / "candidate.json"
    report["binaries"][1]["sha256"] = "candidate"
    # A single bad observation can disappear in a median, p95 or maximum.
    sample = configs[0]["samples"][1]
    for key, bad in (("elapsedNs", -1), ("peakResidentBytes", 0), ("peakResidentBytes", float("nan")),
                     ("replyNs", [200, -1]), ("replyNs", [1]), ("replyNs", [True, 100])):
        original = sample[key]
        sample[key] = bad
        candidate.write_text(json.dumps(report))
        assert "invalid" in run(2, "check", policy, candidate)
        sample[key] = original
    # Two outliers lie above nearest-rank p95. Three affect it.
    for sample in configs[0]["samples"][:2]:
        sample["replyNs"] = [200, 180]
    candidate.write_text(json.dumps(report))
    run(0, "check", policy, candidate)
    configs[0]["samples"][2]["replyNs"] = [200, 180]
    configs[0]["samples"][0]["peakResidentBytes"] = 900
    candidate.write_text(json.dumps(report))
    result = run(1, "check", policy, candidate)
    assert "shortP95Ns: 1.800" in result and "peakResidentBytes: 1.800" in result and "medianNs" not in result
    assert "identical binaries" in run(2, "calibrate", inputs[0], inputs[1], candidate, "--output", policy)
    report["metadata"]["environment"]["runner"] = "other"
    candidate.write_text(json.dumps(report))
    run(2, "check", policy, candidate)
    del configs[0]
    candidate.write_text(json.dumps(report))
    assert "missing reference or candidate" in run(2, "check", policy, candidate)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("These tests require Python assertions. Unset PYTHONOPTIMIZE and omit -O.")
    with TemporaryDirectory() as directory:
        main(Path(directory))

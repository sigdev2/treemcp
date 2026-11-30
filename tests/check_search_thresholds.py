"""Verify search calibration and the gate's exit codes through the scripts' CLIs."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/search-thresholds.py"


def run(expected, *args):
    proc = subprocess.run([sys.executable, "-B", SCRIPT, *args], text=True, capture_output=True)
    assert proc.returncode == expected, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc.stdout + proc.stderr


def main(root):
    samples = [{"elapsedNs": 300, "replyNs": [200, 100], "peakResidentBytes": 500} for _ in range(40)]
    configs = [{"workers": 4, "binary": index, "samples": [s.copy() for s in samples]} for index in (1, 0)]
    binary = {"sha256": "reference", "cliStartup": {"samplesNs": [1]}}
    report = {"binaries": [binary.copy(), binary.copy()], "platform": "test", "machine": "test",
              "logicalCpus": 4, "cache": "warm", "corpusVersion": 1, "corpusSha256": {"fixture": "hash"},
              "warmups": 2, "repeats": 7, "tailRepeats": 40, "batchBuffers": None,
              "metadata": {"environment": {"runner": "fixture"}},
              "cases": {"mixed.tail": {"configurations": configs, "requests": ["fixture"]}}}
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
    with TemporaryDirectory() as directory:
        main(Path(directory))

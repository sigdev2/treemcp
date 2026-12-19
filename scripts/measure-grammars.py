"""Compare installed binaries on identical, bounded stdio requests."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import runpy
from statistics import median
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from check_workspace import wire_session

resources = runpy.run_path(str(Path(__file__).with_name("benchmark-search.py")))["process_resources"]
SOURCES = {
    "python": "def fN(x): return x\n",
    "cpp": "int fN(int x) { return x; }\n",
    "ruby": "def fN(x); x; end\n",
    "kotlin": "fun fN(x: Int) = x\n",
    "swift": "func fN(_ x: Int) -> Int { x }\n",
    "php": "function fN($x) { return $x; }\n",
    "haskell": "fN x = x\n",
    "zig": "fn fN(x: i32) i32 { return x; }\n",
    "csharp": "static int fN(int x) { return x; }\n",
}


def generate(language):
    text = "".join(SOURCES[language].replace("N", str(i)) for i in range(500))
    if language == "php":
        return "<?php\n" + text
    if language == "csharp":
        return "class Box {\n" + text + "}\n"
    return text


def measure(binaries, root, attempts):
    order = list(binaries)
    samples = {key: defaultdict(list) for key in order}
    peaks = {key: {} for key in order}
    for _ in range(attempts):
        for key in order:
            start = perf_counter()
            with wire_session(binaries[key], root, "--workers", "1") as (_, _, request):
                if request("ping", {}) != {}:
                    raise ValueError(f"{key} ping failed")
                samples[key]["startup"].append((perf_counter() - start) * 1000)
        order.reverse()
    for language in SOURCES:
        args = dict(language=language, source=generate(language), maxDepth=0)
        for key in order:
            child = []
            with wire_session(binaries[key], root, "--workers", "1", process=child.append) as (_, _, request):
                languages = request("tools/call", dict(name="languages"))["structuredContent"]["languages"]
                if language not in {entry["id"] for entry in languages}:
                    if key == "candidate" or language in ("python", "cpp"):
                        raise ValueError(f"{key} is missing {language}")
                    continue
                for i in range(attempts + 1):
                    start = perf_counter()
                    tree = request("tools/call", dict(name="syntax_tree", arguments=args))["structuredContent"]
                    elapsed = (perf_counter() - start) * 1000
                    if tree["hasSyntaxErrors"] or len(tree["nodes"]) != 1:
                        raise ValueError((language, tree))
                    if i:
                        samples[key][language].append(elapsed)
                peaks[key][language] = resources(child[0].pid)[0]
        order.reverse()
    return {key: dict(bytes=binary.stat().st_size,
                      medianMs={k: round(median(v), 3) for k, v in samples[key].items()}, peakBytes=peaks[key])
            for key, binary in binaries.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--attempts", type=int, default=11)
    args = parser.parse_args()
    if args.attempts < 1:
        parser.error("Use a positive attempt count")
    with tempfile.TemporaryDirectory() as tmp:
        binaries = dict(baseline=args.baseline.resolve(), candidate=args.candidate.resolve())
        print(json.dumps(measure(binaries, Path(tmp), args.attempts), indent=2))

"""Check the required CTest suites in a preset's --show-only=json-v1 output."""

import argparse
import json
from pathlib import Path


COMMON = {
    "workspace.filters", "search.scanner-imports", "search.scanner-budget", "search.scanner-failure", "search.scanner-oom",
    "bootstrap.runtime", "bootstrap.cli", "bootstrap.broken-grammar", "docs.examples",
    "protocol.decoder", "protocol.stdio", "search.stdio", "search.cli",
    "search.queries", "search.skeleton", "search.graph", "search.trials", "scheduler.workers", "scheduler.stdio",
    "workspace.source-limits", "search.plan", "search.analysis", "search.symbols", "search.inspection", "search.repository", "workspace.ignore-pattern", "workspace.ignore", "workspace.stdio",
    "batch.correctness", "batch.corpus", "scheduler.publication", "benchmark.mixed",
    "workspace.changed-read", "workspace.read-only", "workspace.entry-replacement", "benchmark.thresholds",
    "scheduler.thread-start", "scheduler.stdio-gates", "search.query-compile", "installer.local-release", "installer.inputs",
}
LINUX = {"batch.shared-work", "search.parallel-order", "workspace.traversal-limits"}
TSAN = {"search.scanner-budget", "scheduler.workers", "scheduler.publication", "scheduler.stdio", "protocol.stdio",
        "batch.correctness", "batch.shared-work", "search.parallel-order", "scheduler.thread-start",
        "scheduler.stdio-gates", "search.query-compile"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preset", choices=("windows-debug", "windows-release",
                                           "linux-debug", "linux-release", "linux-asan", "linux-tsan"))
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    required = COMMON.copy()
    if args.preset.startswith("linux-"):
        required.update(LINUX)
    if args.preset == "linux-asan":
        required.update(("protocol.session-memory", "search.request-cleanup"))
    if args.preset == "linux-tsan":
        required = TSAN

    tests = json.loads(args.inventory.read_text(encoding="utf-8"))["tests"]
    enabled = {test["name"] for test in tests
               if not any(prop["name"] == "DISABLED" and prop["value"]
                          for prop in test.get("properties", []))}
    missing = required - enabled
    if missing:
        raise SystemExit(f"{args.preset} missing or disabled suites: {', '.join(sorted(missing))}")
    print(f"{args.preset}: all {len(required)} required suites enabled")


if __name__ == "__main__":
    main()

"""Compare the complete vendored subset with immutable upstream Git objects."""

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "third_party"


def verify(dep, cache, patches):
    name, revision = dep["name"], dep["commit"]
    if not re.fullmatch("[a-z0-9-]+", name) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Invalid dependency name or revision")
    repo = cache / name

    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=repo,
                                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})

    if not repo.exists():
        repo.mkdir(parents=True)
        git("init", "--bare", "-q")
    try:
        git("cat-file", "-e", revision)
    except subprocess.CalledProcessError:
        if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", dep["repository"]):
            raise ValueError("Expected an upstream GitHub repository")
        git("fetch", "--quiet", "--depth=1", "--no-tags", dep["repository"] + ".git", revision)
    git("fsck", "--no-reflogs", "--no-dangling", revision)
    upstream = {}
    if git("cat-file", "-t", revision).strip() != b"commit":
        raise ValueError(f"{name}: revision must be a commit")
    for line in git("ls-tree", "-rz", revision).decode().split("\0")[:-1]:
        info, path = line.split("\t", 1)
        if any(path.startswith(d + "/") for d in dep["vendoredDirectories"]) or path in [
                "LICENSE", *dep.get("additionalFiles", [])]:
            mode, kind, oid = info.split()
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError(f"{name}/{path}: unexpected upstream file type")
            upstream[path] = oid
    for path in dep.get("excludedFiles", []):
        del upstream[path]
    directory = VENDOR / name
    files = {p.relative_to(directory).as_posix(): p for p in directory.rglob("*") if p.is_file()}
    if files.keys() != upstream.keys() or len(files) != dep["vendoredFiles"]:
        raise ValueError(f"{name}: inventory differs: {files.keys() ^ upstream.keys()}")

    changed = set()
    for path, file in files.items():
        if file.is_symlink():
            raise ValueError(f"{name}/{path}: unexpected symlink")
        data = file.read_bytes()
        if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() == upstream[path]:
            continue
        changed.add(path)
        original = git("cat-file", "blob", upstream[path])
        patch = b"".join(difflib.diff_bytes(difflib.unified_diff, original.splitlines(True), data.splitlines(True)))
        if hashlib.sha256(patch).hexdigest() != patches.pop(f"{name}/{path}", None):
            raise ValueError(f"{name}/{path}: unreviewed local patch")
    if changed != dep.get("localChanges", {}).keys():
        raise ValueError(f"{name}: undocumented or missing changes: {changed}")
    print(f"{name} {revision}: {len(files)} files, {len(changed)} reviewed patches")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="private directory for upstream bare repositories")
    args = parser.parse_args()
    reviewed = json.loads((ROOT / "packaging/vendor-patches.json").read_bytes())
    for dependency in json.loads((VENDOR / "dependencies.lock.json").read_bytes())["dependencies"]:
        verify(dependency, args.cache, reviewed)
    if reviewed:
        raise ValueError(f"Unused patches: {list(reviewed)}")

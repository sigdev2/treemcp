"""Prepare a new reference kit from the reviewed Qt repository archives."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


LOCK = Path(__file__).resolve().parents[1] / "packaging/toolchain.json"


def download(url, target):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as response, target.open("wb") as output:
                if not response.url.startswith("https://"):
                    raise ValueError("Insecure Qt mirror")
                shutil.copyfileobj(response, output)
            return
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(3)


def archive_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def prepare(destination, archives=None, source=False):
    lock = json.loads(LOCK.read_bytes())
    parts = {"windows": "qt", "mingw": "mingw"} if sys.platform == "win32" else {"linux": "qt", "icu": "qt/lib"}
    if source:
        parts["source"] = "source"
    with tempfile.TemporaryDirectory() as staging:
        verified = {}
        for part in parts:
            pin = lock[part]
            filename = pin["url"].split("/")[-1]
            archive = Path(staging) / filename
            if archives:
                shutil.copyfile(archives / filename, archive)
            else:
                download(pin["url"], archive)
            if archive_digest(archive) != pin["sha256"]:
                raise ValueError(f"SHA-256 mismatch for {filename}")
            verified[part] = archive
            print("Verified", filename, flush=True)

        # Verify the entire set before extracting anything. Never merge with an old kit.
        destination.mkdir(parents=True)
        for part, archive in verified.items():
            directory = destination / parts[part]
            directory.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cmake", "-E", "tar", "xf", archive], cwd=directory, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--archives", type=Path, help="use local files with the locked archive names")
    parser.add_argument("--source", action="store_true", help="also extract Qt Base for ThreadSanitizer")
    args = parser.parse_args()
    prepare(args.destination, args.archives, args.source)

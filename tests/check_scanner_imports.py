"""Inspect every compiled grammar, including shared scanner headers."""

from pathlib import Path
import re
import subprocess
import sys


nm, *archives = sys.argv[1:]
if len(archives) != 16:
    raise ValueError("Expected sixteen grammar libraries")
for archive in archives:
    symbols = subprocess.check_output([nm, "-u", archive], text=True)
    imports = set(re.findall(r"\bU\s+(\S+)", symbols))
    direct = [s for s in imports if re.fullmatch(r"(?:__imp_)?_?(?:malloc|calloc|free|realloc|strdup|strndup)", s)]
    if direct:
        raise ValueError(f"{Path(archive).name} bypasses parser allocator: {direct}")
    print(Path(archive).name, sorted(s for s in imports if "ts_current_" in s))

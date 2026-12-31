"""Exercise the pre-extraction and pre-execution checks without network access."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def kit(directory):
    pins = (ROOT / "packaging/toolchain.sha256").read_text().splitlines()
    assert pins == [f"{hashlib.sha256((ROOT / path).read_bytes()).hexdigest()}  {path}"
                    for path in ("scripts/install-qt.py", "packaging/toolchain.json")]
    prepare = runpy.run_path(str(ROOT / "scripts/install-qt.py"))["prepare"]
    lock = json.loads((ROOT / "packaging/toolchain.json").read_bytes())
    destination = directory / "kit"
    for platform, parts in [("win32", ("windows", "mingw")), ("linux", ("linux", "icu", "source"))]:
        for bad in parts:
            for name in parts:
                content = name.encode()
                lock[name]["sha256"] = hashlib.sha256(content).hexdigest()
                archive = directory / lock[name]["url"].split("/")[-1]
                archive.write_bytes(content + (b"!" if name == bad else b""))
            local = directory / "lock.json"
            local.write_text(json.dumps(lock))
            with patch.dict(prepare.__globals__, LOCK=local), patch("sys.platform", platform), \
                    patch("subprocess.run") as extract:
                try:
                    prepare(destination, directory, source=platform == "linux")
                except ValueError as error:
                    assert "SHA-256 mismatch" in str(error), error
                else:
                    raise AssertionError(f"Accepted modified {bad}")
                extract.assert_not_called()
                assert not destination.exists()


def installer(directory):
    guide = (ROOT / "docs/user/install.md").read_text(encoding="utf-8")
    windows = os.name == "nt"
    name = "install.ps1" if windows else "install.sh"
    source = ROOT / "scripts" / name
    destination = directory / name
    version = re.search(r"project\(treemcp VERSION ([0-9.]+) ", (ROOT / "CMakeLists.txt").read_text())[1]
    asset = f"treemcp-{version}-{name}"
    url = f"https://github.com/sigdev2/treemcp/releases/download/v{version}/{asset}"
    if windows:
        snippet = re.search(r"^```powershell\n(.*?)\n```", guide, re.M | re.S)[1]
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        mock = """
function Invoke-WebRequest([string]$Uri, [string]$OutFile, [switch]$UseBasicParsing) {
    if ($Uri -cne $env:EXPECTED_URL) { throw 'Unexpected URL' }
    Copy-Item -LiteralPath fixture -Destination $OutFile
}
"""
        encoded = base64.b64encode((mock + snippet).encode("utf-16le")).decode("ascii")
        command = [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    else:
        snippet = re.search(r"^```bash\n(.*?)\n```", guide, re.M | re.S)[1]
        command = ["bash", "-eu", "-c", """
curl() {
    [[ $* == *" $EXPECTED_URL -o "* ]] || exit 2
    cp fixture "${!#}"
}
""" + snippet]
    for modified in (True, False):
        (directory / "fixture").write_bytes(source.read_bytes() + (b"!" if modified else b""))
        run = subprocess.run(command, cwd=directory, capture_output=True, timeout=15,
                             env=dict(os.environ, EXPECTED_URL=url))
        if modified:
            assert run.returncode and not destination.exists(), run
        else:
            assert run.returncode == 0 and destination.read_bytes() == source.read_bytes(), run


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Release checks require assertions")
    with tempfile.TemporaryDirectory() as tmp:
        kit(Path(tmp))
        installer(Path(tmp))

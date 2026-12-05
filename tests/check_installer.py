"""Exercise the release installer with a local archive and an isolated user directory."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
WINDOWS = os.name == "nt"


def make_release(root, executable):
    name = "treemcp-1.2.3-" + ("win64" if WINDOWS else "Linux")
    package = root / name
    (package / "bin").mkdir(parents=True)
    (package / "data").mkdir()
    (package / "data" / ".resource").write_bytes(b"original")
    if WINDOWS:
        shutil.copyfile(executable, package / "bin/treemcp.exe")
        archive = root / (name + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
            for path in package.rglob("*"):
                output.write(path, path.relative_to(root))
    else:
        program = package / "bin/treemcp"
        program.write_text('#!/bin/sh\ntest "$1" = --self-check\n', encoding="ascii")
        program.chmod(0o755)
        (package / "data/link").symlink_to(".resource")
        archive = root / (name + ".tar.gz")
        with tarfile.open(archive, "w:gz") as output:
            output.add(package, arcname=name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (root / "SHA256SUMS").write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
    return name


def check(root, package, xdg):
    home = root / "home"
    home.mkdir(parents=True)
    env = dict(os.environ, HOME=str(home), LOCALAPPDATA=str(home), RELEASE=str(root.parent / "release"))
    if WINDOWS:
        # Resolve the installer's two external operations inside this process only.
        # The alias takes precedence over its registry/PATH function.
        env["INSTALLER"] = str(SCRIPTS / "install.ps1")
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", """
            $ErrorActionPreference = 'Stop'
            function Invoke-WebRequest([string]$Uri, [string]$OutFile, [switch]$UseBasicParsing) {
                Copy-Item -LiteralPath (Join-Path $env:RELEASE ($Uri.Split('/')[-1])) -Destination $OutFile
            }
            function Skip-PathUpdate([string]$Bin) {}
            Set-Alias Add-TreeMcpToPath Skip-PathUpdate
            & $env:INSTALLER
        """]
        data = home / "Programs/TreeMCP"
        stable = data / "bin/treemcp.exe"
    else:
        mock = root / "curl"
        mock.write_text('#!/bin/bash\ncp -- "$RELEASE/${4##*/}" "$6"\n', encoding="ascii")
        mock.chmod(0o755)
        env["PATH"] = str(root) + os.pathsep + env["PATH"]
        env.pop("XDG_DATA_HOME", None)
        if xdg is not None:
            env["XDG_DATA_HOME"] = xdg
        data = (Path(xdg) if xdg and Path(xdg).is_absolute() else home / ".local/share") / "treemcp"
        stable = home / ".local/bin/treemcp"
        command = ["bash", str(SCRIPTS / "install.sh")]

    def install(expect_success=True):
        result = subprocess.run(command, env=env, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if expect_success:
            assert result.returncode == 0, result.stdout
        else:
            assert result.returncode != 0 and b"Unexpected contents" in result.stdout, result.stdout

    install()
    target = data / package
    assert stable.samefile(target / "bin" / stable.name)
    subprocess.run([stable, "--self-check"], cwd=root.parent, env=env, check=True)
    if xdg == "relative":
        assert not (root / xdg).exists()
    if xdg is not None:
        return
    install()
    program = target / "bin" / stable.name
    with program.open("ab") as output:
        output.write(b"changed")
    install(False)
    shutil.copyfile(root.parent / "release" / package / "bin" / stable.name, program)
    resource = target / "data/.resource"
    resource.write_bytes(b"modified")  # Same length. Archive marker still matches.
    install(False)
    assert resource.read_bytes() == b"modified"
    resource.unlink()
    install(False)
    resource.write_bytes(b"original")
    extra = target / "bin/unexpected"
    extra.touch()
    install(False)
    extra.unlink()
    if not WINDOWS:
        link = target / "data/link"
        link.unlink()
        link.symlink_to(resource)  # Same bytes through a different link target.
        install(False)
        link.unlink()
        link.symlink_to(".resource")
    install()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Installer tests require Python assertions")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        package = make_release(root / "release", Path(sys.argv[1]))
        for i, xdg in enumerate([None] if WINDOWS else [None, "", "relative", str(root / "absolute data")]):
            check(root / str(i), package, xdg)

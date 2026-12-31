"""Exercise the pre-extraction and pre-execution checks without network access."""

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def ubuntu_runtime():
    from ubuntu_runtime import check_libstdcxx

    check = runpy.run_path(str(ROOT / "scripts/check-package.py"))["check_cpp_runtime"]
    alias = "lib/libstdc++.so.6"
    target = alias + ".0.30"
    graph = {"bin/treemcp": [alias], alias: [target]}
    hashes = [{"alg": "SHA-256", "content": "a" * 64}]
    for revision in (4, 5, 10):
        version = f"12.3.0-1ubuntu1~22.04.{revision}"
        purl = f"pkg:deb/ubuntu/libstdc++6@{version}?arch=amd64"
        runtime = {target: dict(component="libstdc++6", version=version, purl=purl, sha256="a" * 64)}
        prop = dict(name="treemcp:provider-version", value=version)
        components = {alias: dict(hashes=hashes), target: dict(hashes=hashes, purl=purl, properties=[prop])}
        for verify, args in [(check_libstdcxx, (version,)), (check, (runtime, components, graph))]:
            try:
                verify(*args)
            except ValueError as error:
                assert revision == 4 and "USN-9793-1" in str(error), error
            else:
                assert revision >= 5, "Accepted an unpatched Ubuntu libstdc++"
    prop["value"] = "12.3.0-1ubuntu1~22.04.4"
    try:
        check(runtime, components, graph)
    except ValueError as error:
        assert "Inconsistent libstdc++" in str(error)
    else:
        raise AssertionError("Accepted an inconsistent CycloneDX provider version")


def kit(directory):
    pins = (ROOT / "packaging/toolchain.sha256").read_text().splitlines()
    assert pins == [f"{hashlib.sha256((ROOT / path).read_bytes()).hexdigest()}  {path}"
                    for path in ("scripts/install-qt.py", "packaging/toolchain.json")]
    prepare = runpy.run_path(str(ROOT / "scripts/install-qt.py"))["prepare"]
    sample = directory / "sample.archive"
    payload = b"kit" * 800000
    sample.write_bytes(payload)
    with patch.object(Path, "read_bytes", side_effect=AssertionError("Expected a streaming digest")):
        assert prepare.__globals__["archive_digest"](sample) == hashlib.sha256(payload).hexdigest()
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


@contextmanager
def must_reject(label):
    try:
        yield
    except ValueError:
        return
    raise AssertionError(f"Accepted {label}")


def check_dependencies():
    checks = runpy.run_path(str(ROOT / "scripts/check-package.py"))
    validate = checks["dependency_graph"]
    app = dict(ref="app", dependsOn=["program", "lib"])
    program = dict(ref="program", dependsOn=["lib"])
    lib = dict(ref="lib", dependsOn=[])
    components = {"program": {}, "lib": {}}
    entries = [app, program, lib]
    assert validate(entries, "app", components, components)["program"] == ["lib"]
    for invalid in (entries + [program], [app, lib], [program, lib],
                    entries + [dict(ref="unknown", dependsOn=[])],
                    [app, dict(program, dependsOn=["missing"]), lib],
                    [app, dict(program, dependsOn=["lib", "lib"]), lib]):
        with must_reject(f"inconsistent dependency graph {invalid}"):
            validate(invalid, "app", components, components)

    for windows in (False, True):
        name = "treemcp-1.2.3-" + ("win64" if windows else "Linux")
        filename = name + (".zip" if windows else ".tar.gz")
        info = {"type": "application", "bom-ref": name, "name": filename, "version": "1.2.3"}
        checks["check_application"](info, filename, "1.2.3", windows)
        for field in info:
            with must_reject(f"incorrect {field} in application metadata"):
                checks["check_application"]({**info, field: "stale"}, filename, "1.2.3", windows)
        with must_reject("the wrong platform"):
            checks["check_application"](info, filename, "1.2.3", not windows)

        program = "bin/treemcp.exe" if windows else "bin/treemcp"
        library = "bin/Lib.dll" if windows else "lib/Lib.so"
        runtime = {program: dict(component="treemcp", imports=["lib.dll" if windows else "Lib.so", "system"],
                                 host=["system"]), library: dict(component="lib", imports=[], host=[])}
        graph = {program: [library, "vendor"], library: []}
        args = (runtime, set(runtime), {"vendor"}, windows)
        checks["check_native_dependencies"](graph, *args)
        for deps in ([], [library], ["vendor"], [program, library, "vendor"]):
            with must_reject(f"wrong program dependencies {deps}"):
                checks["check_native_dependencies"]({**graph, program: deps}, *args)
        if not windows:
            runtime[program]["imports"][0] = "lib.so"
            with must_reject("incorrect ELF import case"):
                checks["check_native_dependencies"](graph, *args)


def check_document_versions():
    from check_docs import REPOSITORY, check_versions

    version = "1.2.3"
    for text in ("**v1.0.0**", "`v1.0.0`", "refs/tags/v1.0.0", f"{REPOSITORY}/releases",
                 f"{REPOSITORY}/releases/latest", f"{REPOSITORY}/releases?q=tag%3Av1.0.0",
                 f"{REPOSITORY}/tree/main", f"{REPOSITORY}/blob/dev/README.md",
                 "https://raw.githubusercontent.com/sigdev2/treemcp/v1.0.0/scripts/install.sh"):
        with must_reject(text):
            check_versions("example", text, version)
    check_versions("example", f"{REPOSITORY}/releases?q=tag%3Av{version}", version)
    check_versions("example", "https://github.com/owner/other/releases/tag/v1.0.0", version)
    check_versions("example", f"{REPOSITORY}/blob/v{version}/SECURITY.md", version, packaged=True)


def installer(directory):
    guide = (ROOT / "docs/user/install.md").read_text(encoding="utf-8")
    windows = os.name == "nt"
    name = "install.ps1" if windows else "install.sh"
    source = ROOT / "scripts" / name
    scratch = directory / "temporary downloads"
    scratch.mkdir()
    marker = directory / "executed"
    version = re.search(r"project\(treemcp VERSION ([0-9.]+) ", (ROOT / "CMakeLists.txt").read_text())[1]
    asset = f"treemcp-{version}-{name}"
    url = f"https://github.com/sigdev2/treemcp/releases/download/v{version}/{asset}"
    language = "powershell" if windows else "bash"
    snippet, = re.findall(rf"^```{language}\n(.*?)\n```", guide, re.M | re.S)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert snippet.count(digest) == 1 and snippet.count(url) == 1
    # Exercise the exact download and execution path with a harmless installer.
    # The signed package tests separately exercise the real installer logic.
    payload = (b"Set-Content -LiteralPath executed -Value OK\nif ($env:FAIL_RUN) { throw 'failed' }\n"
               if windows else b'echo OK > executed\n[[ -z $FAIL_RUN ]]\n')
    snippet = snippet.replace(digest, hashlib.sha256(payload).hexdigest())
    if windows:
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        mock = """
function Invoke-WebRequest([string]$Uri, [string]$OutFile, [switch]$UseBasicParsing) {
    if ($Uri -cne $env:EXPECTED_URL) { throw 'Unexpected URL' }
    Copy-Item -LiteralPath fixture -Destination $OutFile
    if ($env:FAIL_DOWNLOAD) { throw 'download failed' }
}
"""
        encoded = base64.b64encode((mock + snippet).encode("utf-16le")).decode("ascii")
        command = [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    else:
        command = ["bash", "-c", """
curl() {
    [[ $* == *" $EXPECTED_URL -o "* ]] || exit 2
    cp fixture "${!#}" && [[ -z $FAIL_DOWNLOAD ]]
}
""" + snippet]
    for case in ("modified", "download", "failed", "ok"):
        (directory / "fixture").write_bytes(payload + (b"# changed" if case == "modified" else b""))
        env = dict(os.environ, EXPECTED_URL=url, TMPDIR=str(scratch), TEMP=str(scratch), TMP=str(scratch),
                   FAIL_DOWNLOAD="1" if case == "download" else "", FAIL_RUN="1" if case == "failed" else "")
        run = subprocess.run(command, cwd=directory, capture_output=True, timeout=15,
                             env=env)
        assert (run.returncode == 0) == (case == "ok"), run
        assert marker.exists() == (case in ("failed", "ok")), run
        assert not list(scratch.iterdir()), run
        marker.unlink(missing_ok=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Release checks require assertions")
    if sys.platform == "linux" and shutil.which("dpkg"):
        ubuntu_runtime()
    check_dependencies()
    check_document_versions()
    with tempfile.TemporaryDirectory() as tmp:
        kit(Path(tmp))
        installer(Path(tmp))

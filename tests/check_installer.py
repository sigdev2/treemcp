"""Exercise the release installer with a local archive and an isolated user directory."""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SKILL = Path("integrations/opencode-v2/.opencode/skills/structural-search")
WINDOWS = os.name == "nt"


def sign_fixtures(root):
    """Exercise the platform verifier with a disposable key and a test-only installer copy."""
    marker = re.compile(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.S)
    scripts = [(SCRIPTS / ("install." + suffix)).read_text(encoding="utf-8") for suffix in ("ps1", "sh")]
    win, linux = (marker.findall(script) for script in scripts)
    assert len(win) == 1 and win == linux
    cmake = (SCRIPTS.parent / "CMakeLists.txt").read_text()
    tag = "'v" + re.search(r"project\(treemcp VERSION ([0-9.]+) ", cmake)[1] + "'"
    assert all(script.count(tag) == 1 for script in scripts)
    releases = (("release", "v1.2.3"), ("upgrade", "v1.2.4"))
    if WINDOWS:
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        for directory, version in releases:
            shutil.copyfile(SCRIPTS / "sign-release.ps1", root / directory / "sign-release.ps1")
            for script, name in zip(scripts, ("install.ps1", "install.sh")):
                source = marker.sub("FIXTURE_CERTIFICATE", script).replace(tag, f"'{version}'")
                (root / directory / name).write_bytes(source.encode("utf-8"))
        subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-File", Path(__file__).with_name("sign_installer_fixture.ps1").resolve()],
                       cwd=root, check=True)
        return root / "release/install.ps1"

    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "1",
                    "-subj", "/CN=Installer fixture", "-keyout", "fixture.key", "-out", "fixture.crt"],
                   cwd=root, check=True, stderr=subprocess.PIPE)
    source = marker.sub((root / "fixture.crt").read_text().strip(), scripts[1])
    for directory, version in releases:
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", "../fixture.key", "-out",
                        "SHA256SUMS.sig", "SHA256SUMS"], cwd=root / directory, check=True)
        (root / directory / "install.sh").write_bytes(source.replace(tag, f"'{version}'").encode("utf-8"))
    return root / "release/install.sh"


def make_release(root, executable, version="1.2.3", guide=None):
    name = f"treemcp-{version}-" + ("win64" if WINDOWS else "Linux")
    package = root / name
    (package / "bin").mkdir(parents=True)
    (package / "data").mkdir()
    (package / "data" / ".resource").write_bytes(b"original")
    skill = package / "share/doc/treemcp" / SKILL
    shutil.copytree(SCRIPTS.parent / SKILL, skill)
    if guide is not None:
        (skill / "references/cli-call.md").write_bytes(guide)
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
    archives = [root / f"treemcp-{version}-{suffix}" for suffix in ("win64.zip", "Linux.tar.gz")]
    files = archives + [path.with_name(path.name + ".cdx.json") for path in archives]
    for path in files:
        if path != archive:
            path.write_bytes(b"fixture")
    sums = "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in files)
    (root / "SHA256SUMS").write_bytes(sums.encode("ascii"))
    return name


def check(root, package, xdg, installer, next_package):
    home = root / ("test home" if WINDOWS else "home")
    home.mkdir(parents=True)
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home),
               RELEASE=str(root.parent / "release"), INSTALLER=str(installer), RELEASE_TAG="v1.2.3")
    env.pop("XDG_CONFIG_HOME", None)
    project = home / "test project"
    cwd = project / "src"
    cwd.mkdir(parents=True)
    if WINDOWS:
        # Reproduce runners with a short USERPROFILE and a long working directory.
        # Volumes without 8.3 aliases return the original spelling.
        import ctypes
        short = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetShortPathNameW(str(home), short, len(short))
        assert 0 < size < len(short)
        env["USERPROFILE"] = short.value
        # Resolve the installer's external operations inside this process only.
        # The alias takes precedence over its registry/PATH function.
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", """
            $ErrorActionPreference = 'Stop'
            [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
            function Invoke-WebRequest([string]$Uri, [string]$OutFile, [switch]$UseBasicParsing) {
                if (!$Uri.StartsWith("https://github.com/sigdev2/treemcp/releases/download/$env:RELEASE_TAG/")) {
                    throw $Uri
                }
                Write-Host "Downloaded $($Uri.Split('/')[-1])"
                Copy-Item -LiteralPath (Join-Path $env:RELEASE ($Uri.Split('/')[-1])) -Destination $OutFile
                if ($env:TEST_STAGE_LOCK -and $OutFile.EndsWith('SHA256SUMS')) {
                    $global:held = [IO.File]::Open($OutFile, 'Open', 'Read', 'Read')
                    if ($env:TEST_STAGE_LOCK -eq 'persistent') { throw 'Simulated download failure' }
                }
            }
            # Release the real file lock on the first retry, without a timer race.
            function Start-Sleep([int]$Milliseconds) {
                Write-Host "Retry delay $Milliseconds"
                if ($env:TEST_STAGE_LOCK -eq 'transient') { $global:held.Dispose() }
                else { Microsoft.PowerShell.Utility\\Start-Sleep -Milliseconds $Milliseconds }
            }
            function Skip-PathUpdate([string]$Bin) {}
            Set-Alias Add-TreeMcpToPath Skip-PathUpdate
            & $env:INSTALLER
        """]
        data = home / "Programs/TreeMCP"
        stable = data / "bin/treemcp.exe"
    else:
        mock = root / "curl"
        mock.write_text("""#!/bin/bash
set -eu
releases=https://github.com/sigdev2/treemcp/releases
url=${@: -3:1}
[[ $url == "$releases/download/$RELEASE_TAG/"* && ${@: -2:1} == -o ]]
echo "Downloaded ${url##*/}"
cp -- "$RELEASE/${url##*/}" "${!#}"
""", encoding="ascii")
        mock.chmod(0o755)
        env["PATH"] = str(root) + os.pathsep + env["PATH"]
        env.pop("XDG_DATA_HOME", None)
        if xdg is not None:
            env["XDG_DATA_HOME"] = xdg
        data = (Path(xdg) if xdg and Path(xdg).is_absolute() else home / ".local/share") / "treemcp"
        stable = home / ".local/bin/treemcp"
        command = ["bash"]

    def install(expect_success=True, answers=None, error=b"Unexpected contents"):
        args = command.copy()
        if not WINDOWS:
            args.append(env["INSTALLER"])
        if answers is not None:
            if WINDOWS:
                args.remove("-NonInteractive")
            else:
                # Exercise the documented pipeline with a separate controlling terminal.
                args = ["script", "-qec", 'cat "$INSTALLER" | bash', "/dev/null"]
        result = subprocess.run(args, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                input=answers or b"", timeout=15)
        if expect_success:
            assert result.returncode == 0, result.stdout
        else:
            assert result.returncode != 0 and error in result.stdout, result.stdout
        return result.stdout

    if xdg is None:
        release = Path(env["RELEASE"])
        manifest = release / "SHA256SUMS"
        signature = release / "SHA256SUMS.sig"
        archive = release / (package + (".zip" if WINDOWS else ".tar.gz"))
        for path in (manifest, signature):
            original = path.read_bytes()
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            output = install(False, error=b"signature verification failed")
            assert b"Downloaded treemcp-" not in output and not stable.exists()
            path.write_bytes(original)
        original = signature.read_bytes()
        signature.write_bytes(original + b"\x00")
        output = install(False, error=b"signature verification failed")
        assert b"Downloaded treemcp-" not in output and not stable.exists()
        signature.unlink()
        output = install(False, error=b"SHA256SUMS.sig")
        assert b"Downloaded treemcp-" not in output and not stable.exists()
        signature.write_bytes(original)
        env.update(RELEASE_TAG="v1.2.4", INSTALLER=str(root.parent / "upgrade" / installer.name))
        assert b"Downloaded treemcp-" not in install(False, error=b"does not match the release tag")
        env.update(RELEASE_TAG="v1.2.3", INSTALLER=str(installer))
        original = archive.read_bytes()
        archive.write_bytes(original + b"modified")
        install(False, error=b"SHA-256 verification")
        archive.write_bytes(original)
        assert not stable.exists() and not (data / package).exists() and not list(data.glob(".install-*"))

    install()
    target = data / package
    assert stable.samefile(target / "bin" / stable.name)
    subprocess.run([stable, "--self-check"], cwd=root.parent, env=env, check=True)
    if xdg == "relative":
        assert not (cwd / xdg).exists()
    if xdg is not None:
        return
    if WINDOWS:
        env["TEST_STAGE_LOCK"] = "transient"
        assert b"Retry delay 50" in install()
        assert not list(data.glob(".install-*"))
        env["TEST_STAGE_LOCK"] = "persistent"
        failed = subprocess.run(command, env=env, cwd=cwd, capture_output=True, timeout=15)
        assert failed.returncode and b"Simulated download failure" in failed.stderr, failed
        assert b"Could not clean up" in failed.stdout and failed.stdout.count(b"Retry delay") == 4, failed
        del env["TEST_STAGE_LOCK"]
    check_skill(install, home, project, env)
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

    env["RELEASE"] = str(root.parent / "upgrade")
    env.update(RELEASE_TAG="v1.2.4", INSTALLER=str(root.parent / "upgrade" / installer.name))
    signature = Path(env["RELEASE"]) / "SHA256SUMS.sig"
    original = signature.read_bytes()
    signature.write_bytes((root.parent / "release/SHA256SUMS.sig").read_bytes())
    assert b"Downloaded treemcp-" not in install(False, error=b"signature verification failed")
    assert stable.samefile(program) and not (data / next_package).exists()
    signature.write_bytes(original)
    check_skill_upgrade(install, home, project)
    assert stable.samefile(data / next_package / "bin" / stable.name)


def check_openssl_prompt(root, installer):
    # Hide all real package managers and privilege tools, even on a root runner.
    tools = root / "tools"
    tools.mkdir()
    for name in ("uname", "mkdir", "flock", "mktemp", "rm"):
        (tools / name).symlink_to(shutil.which(name))
    env = dict(os.environ, HOME=str(root), XDG_DATA_HOME=str(root / "data"), PATH=str(tools),
               SHELL="/bin/sh", INSTALLER=str(installer), OPENSSL=shutil.which("openssl"))

    def mock(name, body):
        path = tools / name
        path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
        path.chmod(0o755)

    mock("sudo", '[[ $1 == -- ]] && shift\nexec "$@"')
    mock("apt-get", '''[[ $* == 'install openssl' ]]
echo installed >> "$HOME/manager"
if [[ $RESULT == fail ]]; then exit 1; fi
if [[ $RESULT == success ]]; then /bin/ln -s "$OPENSSL" "$PATH/openssl"; fi''')
    mock("curl", 'echo "Reached download" >&2\nexit 1')

    def run(answer, interactive=True, result="success"):
        command = ([shutil.which("script"), "-qec", '/bin/cat "$INSTALLER" | /bin/bash', "/dev/null"]
                   if interactive else ["/bin/bash", str(installer)])
        outcome = subprocess.run(command, input=answer, env=dict(env, RESULT=result), cwd=root,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
        assert outcome.returncode != 0, outcome.stdout  # Mock download always fails.
        return outcome.stdout

    manager = root / "manager"
    assert b"No interactive terminal" in run(b"yes\n", interactive=False)
    for answer in (b"\n", b"n\n", b"maybe\n"):
        assert b"declined" in run(answer)
    assert not manager.exists()
    assert b"Reached download" not in run(b"y\n", result="fail")
    assert b"still unavailable" in run(b"yes\n", result="missing")
    accepted = run(b"YES\n")
    assert b"apt-get install openssl" in accepted and b"Reached download" in accepted, accepted
    assert manager.read_text().splitlines() == ["installed"] * 3
    assert b"Reached download" in run(b"", interactive=False)
    assert manager.read_text().splitlines() == ["installed"] * 3


def check_skill(install, home, project, env):
    global_skills = home / ".config/opencode/skills"
    local_skills = project / ".opencode/skills"
    shared = home / ".agents/skills"
    compatible = project / ".claude/skills"
    global_skills.parent.mkdir(parents=True)
    for directory in (local_skills, shared, compatible):
        directory.mkdir(parents=True)
    install()  # No interactive terminal.
    assert not global_skills.exists()
    output = install(answers=b"0\n")
    assert b"skill for TreeMCP 1.2.3?" in output, output
    for index, directory in enumerate((global_skills, shared, local_skills, compatible), 1):
        assert f"{index}) ".encode() + os.fsencode(directory) in output, output
        assert output.count(os.fsencode(directory)) == 1, output
        assert not (directory / SKILL.name).exists()
    assert not global_skills.exists()

    output = install(answers=b"invalid\n99\n3\n")
    installed = local_skills / SKILL.name
    assert b"Installed OpenCode skill" in output, output
    assert (installed / ".treemcp-version").read_bytes() == b"1.2.3\n"
    source = SCRIPTS.parent / SKILL
    for path in source.rglob("*"):
        if path.is_file():
            assert (installed / path.relative_to(source)).read_bytes() == path.read_bytes()
    assert not global_skills.exists() and not any(shared.iterdir()) and not any(compatible.iterdir())

    (installed / "SKILL.md").write_bytes(b"customized")
    flat = shared / "structural-search.md"
    flat.write_bytes(b"another skill")
    output = install(answers=b"1\n")
    assert b"Keeping existing" in output and b"Installed OpenCode skill" in output, output
    assert b"Repair 1.2.3" in output, output
    assert (installed / "SKILL.md").read_bytes() == b"customized"
    assert flat.read_bytes() == b"another skill" and not (shared / SKILL.name).exists()
    assert (global_skills / SKILL.name / "SKILL.md").is_file()

    config = home / "custom config"
    env["XDG_CONFIG_HOME"] = str(config)
    (config / "opencode/skills").mkdir(parents=True)
    output = install(answers=b"\n")
    assert os.fsencode(config / "opencode/skills") in output and os.fsencode(global_skills) not in output, output
    assert not any((config / "opencode/skills").iterdir())
    env.pop("XDG_CONFIG_HOME")


def check_skill_upgrade(install, home, project):
    user = home / ".config/opencode/skills" / SKILL.name
    local = project / ".opencode/skills" / SKILL.name
    unused = project / ".claude/skills"
    guide = Path("references/cli-call.md")
    # Simulate a manual copy from a release without a version marker.
    (local / ".treemcp-version").unlink()
    (local / "SKILL.md").write_bytes((SCRIPTS.parent / SKILL / "SKILL.md").read_bytes())
    (local / "notes.txt").write_bytes(b"local notes")
    output = install()
    assert b"1.2.3 -> 1.2.4" in output, output
    assert (user / ".treemcp-version").read_bytes() == b"1.2.3\n"
    output = install(answers=b"0\n")
    assert b"Update 1.2.3 -> 1.2.4" in output and b"Update unknown -> 1.2.4" in output, output
    assert (user / ".treemcp-version").read_bytes() == b"1.2.3\n"
    assert (local / "notes.txt").is_file()
    output = install(answers=b"a\n")
    assert output.count(b"Installed OpenCode skill for TreeMCP 1.2.4") == 2, output
    assert not any(unused.iterdir())
    for dest in (user, local):
        assert (dest / ".treemcp-version").read_bytes() == b"1.2.4\n"
        assert (dest / guide).read_bytes() == b"updated guide"
        assert not (dest / "notes.txt").exists()
        backup, = dest.parent.glob(".structural-search.backup.*")
        assert (backup / guide).read_bytes() == (SCRIPTS.parent / SKILL / guide).read_bytes()
        if dest == local:
            assert (backup / "notes.txt").read_bytes() == b"local notes"

    (local / guide).write_bytes(b"changed guide")
    output = install(answers=b"1\n")
    assert b"matches TreeMCP 1.2.4" in output and b"Repair 1.2.4" in output, output
    assert (local / guide).read_bytes() == b"updated guide"
    assert len(list(user.parent.glob(".structural-search.backup.*"))) == 1
    assert len(list(local.parent.glob(".structural-search.backup.*"))) == 2


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Installer tests require Python assertions")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        package = make_release(root / "release", Path(sys.argv[1]))
        next_package = make_release(root / "upgrade", Path(sys.argv[1]), "1.2.4", b"updated guide")
        installer = sign_fixtures(root)
        if not WINDOWS:
            check_openssl_prompt(root, installer)
        for i, xdg in enumerate([None] if WINDOWS else [None, "", "relative", str(root / "absolute data")]):
            check(root / str(i), package, xdg, installer, next_package)

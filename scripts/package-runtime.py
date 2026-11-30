"""Collect provenance and notices for the native files CPack actually staged."""

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


def output(*args):
    return subprocess.check_output(args, text=True, encoding="utf-8", errors="replace")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


LINUX_PACKAGES = {
    "libgcc_s.so": "libgcc-s1", "libstdc++.so": "libstdc++6",
    "libglib-2.0.so": "libglib2.0-0", "libgthread-2.0.so": "libglib2.0-0",
    "libpcre.so": "libpcre3", "libz.so": "zlib1g",
}
WINDOWS_HOST = set(
    "advapi32 authz kernel32 mpr msvcrt netapi32 ntdll ole32 shell32 user32 userenv "
    "version winmm ws2_32 api-ms-win-core-synch-l1-2-0".split()
)
LINUX_HOST = {"ld-linux-x86-64.so.2", "libc.so.6", "libm.so.6", "libpthread.so.0", "libdl.so.2", "librt.so.1"}
LICENSES = Path(__file__).resolve().parents[1] / "packaging/licenses"


def ubuntu_library(path):
    package = LINUX_PACKAGES[path.name.split(".so.")[0] + ".so"]
    # Match the bytes to an installed package even on merged-/usr installations.
    files = map(Path, output("dpkg-query", "-L", package).splitlines())
    original = next(p for p in files if p.name == path.name and p.is_file())
    version = output("dpkg-query", "-W", "-f=${Version}", package).strip()
    notices = [Path("/usr/share/doc") / package / "copyright"]
    licenses = Path("/usr/share/common-licenses")
    if package.startswith("libglib"):
        notices.append(licenses / "LGPL-2.1")
    if package in ("libstdc++6", "libgcc-s1"):
        notices.append(licenses / "GPL-3")
    return package, version, original, notices


def prepare(root, docdir, qt, qt_version, compiler, objdump):
    if qt_version != "6.4.1":
        raise ValueError(f"Review Qt {qt_version} notices before packaging")
    windows = sys.platform == "win32"
    program = root / "bin" / ("treemcp.exe" if windows else "treemcp")
    native = sorted((root / ("bin" if windows else "lib")).iterdir())
    if not windows:
        native.append(program)
    names = {p.name.lower() for p in native}
    notice_dir = root / docdir / "runtime"
    notice_dir.mkdir(parents=True, exist_ok=True)
    mingw = compiler.parent.parent / "licenses"
    records = {}
    for path in native:
        if path.is_symlink():
            if path.resolve().parent != path.parent.resolve() or not path.is_file():
                raise ValueError(f"Invalid library link {path.name}")
            continue
        name = path.name.lower()
        if windows:
            imports = re.findall(r"DLL Name:\s*(\S+)", output(objdump, "-p", path), re.I)
        else:
            imports = re.findall(r"\(NEEDED\).*?\[(.*?)\]", output("readelf", "-dW", path))
            imports += [Path(p).name for p in re.findall(
                r"Requesting program interpreter: (.*?)\]", output("readelf", "-lW", path))]
        if not imports and path.name != "libicudata.so.56.1":
            raise ValueError(f"No native imports found for {path.name}")
        host = sorted(i for i in imports if i.lower() not in names)
        for dep in host:
            allowed = dep.lower().removesuffix(".dll") in WINDOWS_HOST if windows else dep in LINUX_HOST
            if not allowed:
                raise ValueError(f"Unreviewed host dependency {path.name} -> {dep}")
        record = {"sha256": digest(path), "imports": sorted(imports), "host": host}
        records[path.relative_to(root).as_posix()] = record
        if path == program:
            record.update(component="treemcp", notices=[f"{docdir}/LICENSE"])
            if windows:
                crt = mingw / "mingw-w64/COPYING.MinGW-w64-runtime.txt"
                shutil.copyfile(crt, notice_dir / crt.name)
                record["notices"].append((notice_dir / crt.name).relative_to(root).as_posix())
            continue
        if name == "qt6core.dll" or name == "libqt6core.so.6.4.1":
            component, version, original = "Qt Core", qt_version, qt
            notices = [LICENSES / f for f in ("QtCore-6.4.1.txt", "LGPL-3.0-only.txt", "GPL-3.0-only.txt")]
        elif windows and name in ("libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll"):
            component = "MinGW-w64 winpthreads" if "pthread" in name else "GCC runtime"
            version = output(compiler, "-dumpfullversion").strip()
            if "pthread" in name:
                version = f"Qt MinGW kit GCC {version}"
                notices = [mingw / "winpthreads/COPYING"]
            else:
                notices = [mingw / "gcc/COPYING3", mingw / "gcc/COPYING.RUNTIME"]
            original = compiler.parent / path.name
            if digest(original) != record["sha256"]:
                original = qt.parent / path.name
                version = f"Qt {qt_version} win64_mingw kit"
        elif not windows and re.fullmatch(r"libicu(data|uc|i18n)\.so\.56\.1", name):
            component, version, original = "ICU", "56.1", qt.parent / path.name
            notices = [LICENSES / "ICU-56.1.txt"]
        elif not windows:
            component, version, original, notices = ubuntu_library(path)
        else:
            raise ValueError(f"Unreviewed bundled library {path.name}")
        if digest(original) != record["sha256"]:
            raise ValueError(f"{path.name} differs from its declared provider {component}")
        destinations = []
        for source in notices:
            dest = notice_dir / component.replace(" ", "-") / source.name
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, dest)
            destinations.append(dest.relative_to(root).as_posix())
        record.update(component=component, version=version, notices=destinations)
    (notice_dir / "libraries.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    stage, docs, qt_lib, qt_ver, cxx, dump = sys.argv[1:]
    prepare(Path(stage), docs, Path(qt_lib), qt_ver, Path(cxx), dump)

"""Prepare a single-use OCI bundle from a trusted Linux x86-64 TreeMCP package."""
import argparse
import json
from pathlib import Path
import shutil
import uuid


def prepare(package, project, bundle):
    project = project.resolve(strict=True)
    if not project.is_dir() or project == Path("/") or bundle.resolve().is_relative_to(project):
        raise ValueError("Select a dedicated project and a separate bundle directory")
    bundle.mkdir(mode=0o700)
    root = bundle / "rootfs"
    for directory in ("proc", "work", "bin", "lib", "lib64"):
        (root / directory).mkdir(parents=True)
    shutil.copy(package / "bin/treemcp", root / "bin")
    shutil.copytree(package / "lib", root / "lib", symlinks=True, dirs_exist_ok=True)
    # Include glibc's C.UTF-8 locale so Qt can initialize without a fallback.
    shutil.copytree("/usr/lib/locale/C.utf8", root / "usr/lib/locale/C.utf8")
    # Only the host loader and glibc family supplement the package.
    shutil.copy("/lib64/ld-linux-x86-64.so.2", root / "lib64")
    for lib in ("libc.so.6", "libdl.so.2", "libpthread.so.0", "librt.so.1", "libm.so.6"):
        shutil.copy(Path("/lib/x86_64-linux-gnu", lib), root / "lib")
    deny = "SCMP_ACT_ERRNO"
    config = {
        "ociVersion": "1.1.0",
        "root": {"path": "rootfs", "readonly": True},
        "process": {
            "terminal": False, "cwd": "/work", "user": {"uid": 65534, "gid": 65534},
            "args": ["/bin/treemcp", "--workspace-root", "/work", "--workers", "2"],
            "env": ["LANG=C.UTF-8"], "noNewPrivileges": True,
            "capabilities": {k: [] for k in ("bounding", "effective", "inheritable", "permitted", "ambient")},
            "rlimits": [{"type": "RLIMIT_NOFILE", "hard": 512, "soft": 512},
                        {"type": "RLIMIT_CORE", "hard": 0, "soft": 0}],
        },
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc",
             "options": ["ro", "nosuid", "nodev", "noexec", "subset=pid"]},
            {"destination": "/work", "type": "bind", "source": str(project),
             "options": ["bind", "ro", "nosuid", "nodev", "noexec"]},
        ],
        "linux": {
            "namespaces": [{"type": n} for n in ("pid", "network", "ipc", "uts", "mount", "cgroup")],
            "cgroupsPath": "/treemcp-" + uuid.uuid4().hex,
            "resources": {"memory": {"limit": 2**30, "swap": 2**30}, "pids": {"limit": 24},
                          "cpu": {"quota": 200000, "period": 100000}},
            "seccomp": {
                "defaultAction": "SCMP_ACT_ALLOW",
                "architectures": ["SCMP_ARCH_X86_64"],
                "syscalls": [
                    {"names": ["socket", "socketpair", "fork", "vfork", "unshare", "setns",
                               "mount", "umount2", "ptrace", "io_uring_setup"], "action": deny},
                    # Let glibc fall back to clone. Its flags must include CLONE_THREAD.
                    {"names": ["clone3"], "action": deny, "errnoRet": 38},
                    {"names": ["clone"], "action": deny,
                     "args": [{"index": 0, "op": "SCMP_CMP_MASKED_EQ", "value": 65536, "valueTwo": 0}]},
                ],
            },
        },
    }
    (bundle / "config.json").write_text(json.dumps(config, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "project", "bundle"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.package, args.project, args.bundle)

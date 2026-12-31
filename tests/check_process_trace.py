"""Trace all MCP tools, including workspace selection and release, in the read-only fixture."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
import os
import re

from check_read_only import drop_write_override, exercise, read_only
from check_symbols import FIXTURES


EXPECTED_READS = 19  # Fourteen symbol searches, one syntax tree and two pairs of single and batch searches.
WRITE_CHUNK = 16 * 1024  # StdioServer::writeChunk splits large replies such as tools/list.


def linux_trace(directory, sizes, expected_reads):
    # strace filters file, descriptor, network and process calls. An unfamiliar call in
    # those classes needs review before a new runtime can qualify.
    reads = images = 0
    writes = []
    harmless = set("access arch_prctl brk close epoll_create1 epoll_ctl epoll_wait eventfd2 exit "
                   "exit_group faccessat faccessat2 fstat fstatfs getcwd getdents64 getpid "
                   "getppid gettid lseek newfstatat poll ppoll pread64 readlink readlinkat "
                   "select pselect6 stat statfs statx".split())
    for path in directory.glob("strace.*"):
        lines = path.read_text(errors="replace").splitlines()
        assert lines and lines[-1] == "+++ exited with 0 +++", path
        for line in lines:
            call = line.partition("(")[0]
            if call in ("open", "openat", "openat2", "stat", "newfstatat", "statx", "access", "faccessat", "faccessat2"):
                assert "project-probe-" not in line, line
            if call in harmless or line.startswith(("--- ", "+++ ")):
                continue
            if call == "execve":
                images += 1
            elif call in ("clone", "clone3"):
                assert "CLONE_THREAD" in line, line
            elif call in ("open", "openat", "openat2"):
                assert not re.search(r"O_(WRONLY|RDWR|CREAT|TRUNC|TMPFILE|APPEND)\b", line), line
            elif call in ("mmap", "mprotect"):
                if "PROT_EXEC" in line:
                    assert call == "mmap" and "PROT_WRITE" not in line and "MAP_ANONYMOUS" not in line, line
                assert not ("PROT_WRITE" in line and "MAP_SHARED" in line and "MAP_ANONYMOUS" not in line), line
            elif call == "fcntl":
                assert re.search(r", F_(GETFD|SETFD|GETFL|DUPFD_CLOEXEC)\b", line), line
            elif call == "ioctl":
                # Exact-name lookup reads the workspace directory's casefold flag.
                assert re.match(r"ioctl\(\d+<[^>]+/workspace>, FS_IOC_GETFLAGS, ", line), line
            elif call == "read":
                if re.match(r"read\(\d+<[^>]+/acceptance_fixture\.py>", line) and line.endswith(" = 21"):
                    reads += 1
            elif call == "write":
                if re.match(r"write\(\d+<anon_inode:\[eventfd\]>", line):
                    continue
                assert line.startswith("write(1<pipe:["), line
                writes.append(int(line.rsplit(" = ", 1)[1]))
            else:
                raise AssertionError(line)
    assert images == 1 and reads == expected_reads and writes == sizes, (images, reads, writes, sizes)


def windows_trace(path, sizes, expected_reads):
    lines = path.read_text(errors="replace").splitlines()
    processes = [line for line in lines if re.match(r"Process \d+ starting", line)]
    assert len(processes) == 1 and lines[-1] == processes[0].split(" starting")[0] + " exit code: 0"
    writes = []
    images = {int(addr, 16) for line in lines for addr in re.findall(r"Loaded DLL at (\w+)", line)}
    output_handles = set()
    fixture_handles = set()
    reads = 0
    for line in lines:
        call = line.partition("(")[0]
        if call in ("NtAllocateVirtualMemory", "NtProtectVirtualMemory"):
            # Reject executable private allocations and writable executable protections.
            protection = re.search(r"(?:flProtect|NewProtect)=(\w+)", line)
            assert protection, line
            flags = int(protection[1], 0) & 0xff
            assert flags not in (0x10, 0x20, 0x40, 0x80), line
        elif call in ("NtCreateSection", "NtMapViewOfSection"):
            flags = int(re.search(r", Protect=(\w+)", line)[1], 0) & 0xff
            if flags in (0x10, 0x20, 0x40, 0x80):
                if call == "NtCreateSection":
                    assert flags == 0x10 and "Attributes=0x01000000" in line, line  # SEC_IMAGE
                else:
                    address = re.search(r"BaseAddress=\w+ \[(\w+)\]", line)
                    assert flags == 0x80 and address and int(address[1], 16) in images, line
        elif call in ("NtOpenFile", "NtCreateFile"):
            name = re.search(r'ObjectAttributes=(?:\w+:)?"([^"]*)"', line)[1].lower()
            assert "project-probe-" not in name, line
            assert not re.search(r"\\(?:device\\(?:afd|tcp6?|udp6?|nsi|mup|lanmanredirector)|\?\?\\unc)(?:\\|$)", name), line
            # Console initialization and the Windows security provider open kernel devices.
            if name in (r"\connect", r"\device\condrv\connect", r"\device\ksecdd"):
                continue
            access = re.search(r"DesiredAccess=([^,]+)", line)[1].split("|")
            for right in access:
                if right in ("SYNCHRONIZE", "READ_CONTROL", "GENERIC_READ", "GENERIC_EXECUTE"):
                    continue
                # READ_DATA, READ_EA, EXECUTE/TRAVERSE and READ_ATTRIBUTES.
                assert right.startswith("0x") and not int(right, 16) & ~0xA9, line
            if call == "NtCreateFile":
                assert ", CreateDisposition=1," in line, line  # FILE_OPEN
                options = int(re.search(r"CreateOptions=(\w+)", line)[1], 0)
                assert not options & 0x1000, line  # FILE_DELETE_ON_CLOSE
            if name == "acceptance_fixture.py" and line.endswith(" => 0"):
                fixture_handles.add(re.search(r"FileHandle=\w+ \[(\w+)\]", line)[1])
        elif call == "NtClose":
            fixture_handles.discard(re.search(r"Handle=(-?\w+)", line)[1])
        elif call == "NtReadFile":
            handle = re.search(r"FileHandle=(\w+)", line)[1]
            if handle in fixture_handles and "[0/0x15]" in line and line.endswith(" => 0"):
                reads += 1
        elif call == "NtWriteFile":
            output_handles.add(re.search(r"FileHandle=(\w+)", line)[1])
            assert line.endswith(" => 0"), line
            writes.append(int(re.search(r"IoStatusBlock=\w+ \[0/(\w+)\]", line)[1], 0))
        elif call == "NtSetInformationFile":
            assert "[FilePositionInformation]" in line, line
        elif call == "NtDeviceIoControlFile":
            # Runtime RNG, console initialization/notification and mount point queries.
            code = int(re.search(r"IoControlCode=(\w+)", line)[1], 0)
            assert code in (0x390008, 0x390400, 0x500016, 0x500023, 0x6D0030), line
        elif call.startswith(("NtCreateProcess", "NtCreateUserProcess", "NtSetValueKey",
                              "NtDeleteKey", "NtDeleteValueKey", "NtWriteFile")):
            raise AssertionError(line)
        elif call.startswith("Nt") and call.endswith("File"):
            assert call.startswith("NtQuery"), line
    # Match every native write on one handle to the frames received through the stdout pipe.
    assert reads == expected_reads and len(output_handles) == 1 and writes == sizes, (reads, writes, sizes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("directory", type=Path, help="new evidence directory")
    parser.add_argument("--nttrace", type=Path, help="NtTrace64.exe v1.1 beside NtTrace.cfg")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Tracing requires Python assertions")
    if os.name == "nt" and not args.nttrace:
        parser.error("Windows tracing requires --nttrace")
    program = args.program.resolve()
    directory = args.directory.resolve()
    directory.mkdir(parents=True)
    os.environ["TREEMCP_SEARCH_PROFILE_DIR"] = str(directory)
    os.environ["QT_ENABLE_REGEXP_JIT"] = "1"

    def trace(label, reads, run):
        folder = directory / label
        folder.mkdir()
        if os.name == "nt":
            tracer = args.nttrace.resolve()
            path = folder / "native.log"
            prefix = [tracer, "-config", tracer.with_name("NtTrace.cfg"), "-hd", "-out", path]
        else:
            prefix = ["strace", "-ff", "-yy", "-s", "256", "-e", "trace=%file,%desc,%network,%process,mmap,mprotect",
                      "-o", folder / "strace"]
        sizes = run(prefix)
        if os.name == "nt":
            windows_trace(path, sizes, reads)
        else:
            linux_trace(folder, sizes, reads)
        assert not list(directory.rglob("*.jsonl")), "Release binary wrote a search profile"
        print(f"{label}: one process, {reads} fixture reads, {len(sizes)} writes to stdout")

    def server(prefix):
        frames = exercise(program, prefix)
        return [min(WRITE_CHUNK, size - offset) for size in frames for offset in range(0, size, WRITE_CHUNK)]

    trace("mcp", EXPECTED_READS, server)
    with tempfile.TemporaryDirectory() as temp:
        cwd = Path(temp)
        root = cwd / "workspace"
        root.mkdir()
        source = root / "acceptance_fixture.py"
        contents = b"def expected(): pass\n"
        source.write_bytes(contents)

        def cli(label, command, arguments, reads):
            def run(prefix):
                result = subprocess.run([*prefix, program, "--workspace-root", root, *command], cwd=cwd,
                                        input=json.dumps(arguments).encode() if arguments else b"",
                                        capture_output=True, timeout=30, check=True)
                reply = json.loads(result.stdout)
                if reads:
                    assert b"expected" in result.stdout, reply
                else:
                    assert reply["nodes"] and not reply["hasSyntaxErrors"], reply
                return [len(result.stdout)]
            trace("cli-" + label, reads, run)

        with read_only(cwd, root, source):
            for language, (_, example, *_) in FIXTURES.items():
                cli(language, ["call", "syntax_tree", "--args", "-"],
                    dict(language=language, source=example, maxDepth=1), 0)
            cli("filter", ["call", "structural_search", "--args", "-"],
                dict(language="python", paths=["."], include=["*.py"], query="(identifier) @name"), 1)
            cli("flags", ["search", "outline", "--file", source.name], None, 1)
        assert set(cwd.rglob("*")) == {root, source} and source.read_bytes() == contents
    print(f"{os.name}: no observed persistent writes, child processes, network activity or writable executable memory")


if __name__ == "__main__":
    drop_write_override()
    main()

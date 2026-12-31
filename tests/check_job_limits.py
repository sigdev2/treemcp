"""Run the packaged Windows server under a separate 1 GiB Job Object limit."""

import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import sys
import tempfile

from check_workspace import wire_session


class Basic(c.Structure):
    _fields_ = [("process_time", c.c_longlong), ("job_time", c.c_longlong), ("flags", w.DWORD),
                ("minimum", c.c_size_t), ("maximum", c.c_size_t), ("active", w.DWORD),
                ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]


class Extended(c.Structure):
    _fields_ = [("basic", Basic), ("io", c.c_ulonglong * 6), ("process_limit", c.c_size_t),
                ("job_limit", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]


def check(program, root):
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    job = w.HANDLE(kernel.CreateJobObjectW(None, None))
    if not job:
        raise c.WinError(c.get_last_error())
    try:
        limits = Extended()
        limits.basic.flags = 0x200 | 0x8  # JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        limits.basic.active = 1
        limits.job_limit = 2**30
        if not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)):
            raise c.WinError(c.get_last_error())

        def assign(child):
            # Attach before sending any input to the waiting server.
            if not kernel.AssignProcessToJobObject(job, w.HANDLE(int(child._handle))):
                raise c.WinError(c.get_last_error())

        (root / "dense.py").write_bytes(b"a=b\n" * 2097152)
        with wire_session(program, root, "--workers", "2", process=assign) as (send, receive, request):
            params = dict(name="syntax_tree", arguments=dict(language="python", path="dense.py"))
            pending = {send("tools/call", params) for _ in range(2)}
            for _ in range(2):
                reply, _ = receive()
                pending.remove(reply["id"])
                assert "parser allocation budget" in reply["result"]["content"][0]["text"], reply
            assert request("ping", {}) == {}
        observed = Extended()
        if not kernel.QueryInformationJobObject(job, 9, c.byref(observed), c.sizeof(observed), None):
            raise c.WinError(c.get_last_error())
        assert observed.job_limit == limits.job_limit and 0 < observed.peak_job <= observed.job_limit
        print(f"Two parser budget errors, ping recovered, peak job commit {observed.peak_job} bytes")
    finally:
        kernel.CloseHandle(job)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(sys.argv[1]).resolve(), Path(directory))

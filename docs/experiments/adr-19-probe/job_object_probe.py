"""ADR-19 evidence probe: hard timeouts for untrusted-input parsers on Windows.

Purpose: show, with throw-away stand-in workers (no PDFs, no PHI, no real OCR), which
mechanisms actually stop a hung / runaway worker AND its child processes (e.g. tesseract.exe).

Run:  python job_object_probe.py        (Windows only; needs `psutil` for liveness checks)
Output is plain text; results are recorded in ../adr-19-windows-job-object-probe.md
"""
import ctypes
import ctypes.wintypes as wt
import multiprocessing as mp
import os
import subprocess
import sys
import time
from multiprocessing import connection

import psutil

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]
SHORT_CHILD = [sys.executable, "-c", "import time; time.sleep(2)"]
ALLOC_CHILD = [sys.executable, "-c", "b = bytearray(250*1024*1024); print('child-alloc-ok')"]
MB = 1024 * 1024

# ---------------------------------------------------------------- Windows Job Object (ctypes)
KILL_ON_JOB_CLOSE = 0x2000
DIE_ON_UNHANDLED_EXCEPTION = 0x400
ACTIVE_PROCESS_LIMIT = 0x8
JOB_MEMORY_LIMIT = 0x200


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("r_ops", "w_ops", "o_ops", "r_bytes", "w_bytes", "o_bytes")]


class BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class EXT(ctypes.Structure):
    _fields_ = [("Basic", BASIC), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcess", ctypes.c_size_t), ("PeakJob", ctypes.c_size_t)]


k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateJobObjectW.restype = wt.HANDLE
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]


def make_job(job_memory_bytes=None, active_process_limit=None):
    job = k32.CreateJobObjectW(None, None)
    info = EXT()
    flags = KILL_ON_JOB_CLOSE | DIE_ON_UNHANDLED_EXCEPTION
    if job_memory_bytes:
        flags |= JOB_MEMORY_LIMIT
        info.JobMemoryLimit = job_memory_bytes
    if active_process_limit:
        flags |= ACTIVE_PROCESS_LIMIT
        info.Basic.ActiveProcessLimit = active_process_limit
    info.Basic.LimitFlags = flags
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error())
    return job


def assign(job, pid):
    h = k32.OpenProcess(0x1F0FFF, False, pid)  # PROCESS_ALL_ACCESS
    ok = k32.AssignProcessToJobObject(job, h)
    k32.CloseHandle(h)
    if not ok:
        raise OSError(ctypes.get_last_error())


def alive(pid):
    return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE


# ---------------------------------------------------------------- stand-in workers
def _entry(conn, target, handshake):
    if handshake:
        conn.recv()  # blocks until the supervisor has put this process in the job: "go"
    target(conn)


def w_spawn_sleeper(conn):
    gc = subprocess.Popen(SLEEPER)  # like pytesseract starting tesseract.exe
    conn.send(("gc_pid", gc.pid))
    time.sleep(120)


def w_spawn_sleeper_early(conn):  # starts a child at once (no handshake) to expose late assignment
    time.sleep(0.3)
    gc = subprocess.Popen(SLEEPER)
    conn.send(("gc_pid", gc.pid))
    time.sleep(120)


def w_hang(conn):
    while True:  # stand-in for a native call that never returns
        pass


def w_crash(conn):
    os._exit(3)  # unexpected exit, no result message


def w_try_child(conn):
    try:
        gc = subprocess.Popen(SHORT_CHILD)
        time.sleep(1.0)
        conn.send(("child", "created", "returncode_after_1s=%s" % gc.poll()))
    except OSError as e:
        conn.send(("child", "OSError", "winerror=%s" % getattr(e, "winerror", None)))
    conn.send(("result", "done"))


def w_alloc(conn):
    try:
        _ = bytearray(1500 * MB)
        conn.send(("alloc", "1500MB allocated"))
    except MemoryError:
        conn.send(("alloc", "MemoryError"))
    conn.send(("result", "done"))


def w_tree_alloc(conn):
    held = bytearray(250 * MB)  # worker itself holds 250 MB
    r = subprocess.run(ALLOC_CHILD, capture_output=True, text=True)
    conn.send(("child_rc", r.returncode, "ok" if "child-alloc-ok" in r.stdout else "child failed"))
    conn.send(("result", "done", len(held) > 0))


# ---------------------------------------------------------------- supervisor
def supervise(target, deadline, *, use_job=True, handshake=True, assign_delay=0.0,
              job_memory_bytes=None, active_process_limit=None):
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    p = ctx.Process(target=_entry, args=(child, target, handshake))
    p.start()
    child.close()
    job = make_job(job_memory_bytes, active_process_limit) if use_job else None
    if job:
        if assign_delay:
            time.sleep(assign_delay)
        assign(job, p.pid)
    if handshake:
        parent.send("go")  # only now may the worker do real work
    t0 = time.monotonic()
    msgs, outcome = [], None
    while outcome is None:
        remaining = deadline - (time.monotonic() - t0)
        if remaining <= 0:
            outcome = "timeout"
            break
        ready = connection.wait([parent, p.sentinel], timeout=min(0.2, remaining))
        try:  # a dead worker shows up as EOFError / BrokenPipeError on the pipe, not only via the sentinel
            while parent.poll():
                msgs.append(parent.recv())
        except (EOFError, OSError):
            pass
        if p.sentinel in ready:
            outcome = "exited"
    if outcome == "timeout":
        if job:
            k32.CloseHandle(job)  # KILL_ON_JOB_CLOSE: whole tree dies
        else:
            p.terminate()  # what a plain multiprocessing/subprocess timeout does
    p.join(5)
    elapsed = time.monotonic() - t0
    if job and outcome != "timeout":
        k32.CloseHandle(job)
    got_result = any(m and m[0] == "result" for m in msgs)
    if outcome == "exited" and not got_result:
        classification = "worker_crashed(exitcode=%s)" % p.exitcode
    elif outcome == "timeout":
        classification = "extraction_timeout"
    else:
        classification = "ok(exitcode=%s)" % p.exitcode
    return dict(outcome=outcome, classification=classification, elapsed=round(elapsed, 2),
                exitcode=p.exitcode, worker_alive=p.is_alive(), msgs=msgs)


def gc_pid(res):
    return next((m[1] for m in res["msgs"] if m[0] == "gc_pid"), None)


def cleanup(pid):
    if pid and alive(pid):
        psutil.Process(pid).kill()


def main():
    print("Python", sys.version.split()[0], "| platform", sys.platform)

    r = supervise(w_spawn_sleeper, 3, use_job=False)
    pid = gc_pid(r)
    print("[T1 terminate() only        ] classification=%s elapsed=%ss worker_alive=%s CHILD_ALIVE=%s"
          % (r["classification"], r["elapsed"], r["worker_alive"], alive(pid)))
    cleanup(pid)

    r = supervise(w_spawn_sleeper, 3, use_job=True, handshake=True)
    pid = gc_pid(r)
    time.sleep(0.5)
    print("[T2 job + handshake         ] classification=%s elapsed=%ss worker_alive=%s CHILD_ALIVE=%s"
          % (r["classification"], r["elapsed"], r["worker_alive"], alive(pid)))
    cleanup(pid)

    r = supervise(w_spawn_sleeper_early, 4, use_job=True, handshake=False, assign_delay=1.5)
    pid = gc_pid(r)
    time.sleep(0.5)
    print("[T2b job assigned LATE      ] classification=%s elapsed=%ss worker_alive=%s CHILD_ALIVE=%s  <- child started before assignment escapes the job"
          % (r["classification"], r["elapsed"], r["worker_alive"], alive(pid)))
    cleanup(pid)

    r = supervise(w_try_child, 6, active_process_limit=1)
    print("[T3 ActiveProcessLimit=1    ] classification=%s msgs=%s" % (r["classification"], r["msgs"]))

    r = supervise(w_try_child, 6, active_process_limit=4)
    print("[T3b ActiveProcessLimit=4   ] classification=%s msgs=%s" % (r["classification"], r["msgs"]))

    r = supervise(w_alloc, 15, job_memory_bytes=400 * MB)
    print("[T4 job memory 400MB, alloc 1.5GB] classification=%s msgs=%s exitcode=%s"
          % (r["classification"], r["msgs"], r["exitcode"]))

    r = supervise(w_tree_alloc, 15, job_memory_bytes=400 * MB)
    print("[T5 job memory covers CHILD too: worker 250MB + child 250MB, cap 400MB] classification=%s msgs=%s"
          % (r["classification"], r["msgs"]))

    r = supervise(w_crash, 6)
    print("[T6 unexpected worker exit  ] classification=%s elapsed=%ss exitcode=%s" % (r["classification"], r["elapsed"], r["exitcode"]))

    r = supervise(w_hang, 2)
    print("[T7 hung busy-loop worker   ] classification=%s elapsed=%ss (deadline 2s) worker_alive=%s"
          % (r["classification"], r["elapsed"], r["worker_alive"]))


if __name__ == "__main__":
    main()

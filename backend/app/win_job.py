"""Windows Job Object helpers via `ctypes` (ADR-19). No extra dependency; Windows only.

A Job Object is a kernel container for a process tree. With `KILL_ON_JOB_CLOSE`, closing the last handle to it
terminates every process inside, including children the worker started (for example `tesseract.exe`).
Evidence for each limit: docs/experiments/adr-19-windows-job-object-probe.md.
"""

import ctypes
import ctypes.wintypes as wt

JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
LIMIT_ACTIVE_PROCESS = 0x8
LIMIT_JOB_MEMORY = 0x200
LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x400
LIMIT_KILL_ON_JOB_CLOSE = 0x2000
# Deliberately NOT set: LIMIT_BREAKAWAY_OK / LIMIT_SILENT_BREAKAWAY_OK, so a child cannot leave the job.
PROCESS_TERMINATE = 0x0001
PROCESS_SET_QUOTA = 0x0100
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class IoCounters(ctypes.Structure):
    """Required member of the extended limits structure; unused."""

    _fields_ = [(name, ctypes.c_ulonglong) for name in ("r_ops", "w_ops", "o_ops", "r_bytes", "w_bytes", "o_bytes")]


class BasicLimits(ctypes.Structure):
    """JOBOBJECT_BASIC_LIMIT_INFORMATION."""

    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wt.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wt.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wt.DWORD),
        ("SchedulingClass", wt.DWORD),
    ]


class ExtendedLimits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION."""

    _fields_ = [
        ("Basic", BasicLimits),
        ("Io", IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcess", ctypes.c_size_t),
        ("PeakJob", ctypes.c_size_t),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateJobObjectW.restype = wt.HANDLE
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
kernel32.IsProcessInJob.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.POINTER(wt.BOOL)]
kernel32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]


def last_error(action: str) -> OSError:
    """An OSError carrying only the Windows error code and the name of the failed call."""
    return OSError(ctypes.get_last_error(), action)


def build_limits(memory_cap_bytes: int, active_process_limit: int) -> ExtendedLimits:
    """The limit set of ADR-19: tree kill, one shared memory cap, a process-count ceiling, no breakaway."""
    limits = ExtendedLimits()
    limits.Basic.LimitFlags = (
        LIMIT_KILL_ON_JOB_CLOSE | LIMIT_DIE_ON_UNHANDLED_EXCEPTION | LIMIT_JOB_MEMORY | LIMIT_ACTIVE_PROCESS
    )
    limits.JobMemoryLimit = memory_cap_bytes
    limits.Basic.ActiveProcessLimit = active_process_limit
    return limits


def create_job(memory_cap_bytes: int, active_process_limit: int) -> int:
    """Create a Job Object with the ADR-19 limits and return its handle."""
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise last_error("CreateJobObjectW")
    limits = build_limits(memory_cap_bytes, active_process_limit)
    applied = kernel32.SetInformationJobObject(
        job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
    )
    if not applied:
        error = last_error("SetInformationJobObject")
        kernel32.CloseHandle(job)
        raise error
    return int(job)


def assign_pid(job: int, pid: int) -> None:
    """Put an existing process into the job. Everything it starts afterwards inherits the job."""
    process = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
    if not process:
        raise last_error("OpenProcess")
    assigned = kernel32.AssignProcessToJobObject(job, process)
    error = None if assigned else last_error("AssignProcessToJobObject")
    kernel32.CloseHandle(process)
    if error:
        raise error


def is_pid_in_job(job: int, pid: int) -> bool:
    """True if the process is inside the job (used by tests to prove assignment happened)."""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        raise last_error("OpenProcess")
    inside = wt.BOOL()
    called = kernel32.IsProcessInJob(process, job, ctypes.byref(inside))
    kernel32.CloseHandle(process)
    if not called:
        raise last_error("IsProcessInJob")
    return bool(inside.value)


def close_job(job: int) -> None:
    """Close the job handle; with KILL_ON_JOB_CLOSE this terminates the whole process tree."""
    kernel32.CloseHandle(job)

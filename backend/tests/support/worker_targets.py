"""Stand-in worker functions for the isolation tests. Run inside a spawned worker, so they must be importable.

Synthetic stand-ins only (no documents, no PHI): they hang, crash, hog memory or start children on purpose.
Keep this module's imports light: a worker must not import parsers before the supervisor says `go` (M1-AC10).
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MB = 1024 * 1024


def sleeper_command(seconds: int = 120) -> list[str]:
    """A command line for a long-running child process that is exactly ONE process.

    Not `sys.executable`: inside a virtual environment on Windows that is a launcher stub which starts the real
    interpreter as a second process, so one "child" would use two slots of the job's process limit and the
    process-limit test would depend on a race between the stub and its child (it failed in most runs). The
    real interpreter (`sys._base_executable`, the same as `sys.executable` outside a venv) is a single process,
    like the one child (tesseract.exe) the product limit of 3 is sized for.
    """
    interpreter = getattr(sys, "_base_executable", sys.executable)
    return [interpreter, "-c", f"import time; time.sleep({seconds})"]


def record_pid(path: str) -> None:
    """Write this process id to a file so the test can check it is gone afterwards."""
    Path(path).write_text(str(os.getpid()), encoding="utf-8")


def echo(value: Any) -> Any:
    """Return the argument unchanged (the happy path)."""
    return value


def hang(pid_file: str) -> None:
    """Never return: stand-in for a native parser call that hangs."""
    record_pid(pid_file)
    while True:
        time.sleep(0.2)


def spawn_child_and_hang(pid_file: str) -> None:
    """Start a long-running child (like tesseract.exe), record both pids, then hang."""
    child = subprocess.Popen(sleeper_command())
    Path(pid_file).write_text(f"{os.getpid()},{child.pid}", encoding="utf-8")
    while True:
        time.sleep(0.2)


def hog_memory() -> None:
    """Allocate until the job memory cap refuses (the worker should see MemoryError)."""
    held = []
    while True:
        held.append(bytearray(25 * MB))


def exit_without_result(code: int) -> None:
    """Exit abruptly with no result message: stand-in for a native crash or a pipe break."""
    os._exit(code)


def raise_error() -> None:
    """Raise an exception whose message carries a canary; the message must never be reported."""
    raise ValueError("CANARY-exception-message-Jane-Doe")


def print_canary(text: str) -> str:
    """Write the canary to stdout, stderr and the raw file descriptors, then succeed."""
    print(text)
    print(text, file=sys.stderr)
    os.write(1, text.encode() + b"\n")
    os.write(2, text.encode() + b"\n")
    return "printed"


def write_marker(path: str) -> str:
    """Create a file: proof that the target ran at all."""
    Path(path).write_text("ran", encoding="utf-8")
    return "marker written"


def report_environment() -> dict[str, str]:
    """Return the worker's environment variables (names upper-cased) so tests can assert what was scrubbed."""
    return {name.upper(): value for name, value in os.environ.items()}


def report_loaded_parsers() -> dict[str, bool]:
    """Which parser libraries are already imported when the target starts (they must not be)."""
    return {name: name in sys.modules for name in ("pymupdf", "fitz", "PIL", "sqlalchemy", "psycopg", "httpx")}


def start_children(count: int) -> list[dict[str, Any]]:
    """Try to start `count` long-lived children and report, for each, whether it started and the Windows error if not.

    Children outlive the call on purpose (the job kills them when the run ends): with short-lived children a slow
    machine could let an earlier child exit, free its slot in the process limit, and make the test flaky.
    `earlier_alive` records whether every previously started child was still running when this one was attempted.
    """
    started: list[subprocess.Popen[bytes]] = []
    outcomes: list[dict[str, Any]] = []
    for _ in range(count):
        earlier_alive = all(child.poll() is None for child in started)
        try:
            started.append(subprocess.Popen(sleeper_command(120)))
            outcomes.append({"started": True, "earlier_alive": earlier_alive})
        except OSError as exc:
            outcomes.append(
                {"started": False, "winerror": getattr(exc, "winerror", None), "earlier_alive": earlier_alive}
            )
    return outcomes


def try_breakaway_child() -> dict[str, Any]:
    """Try to start a child that asks to leave the job; report whether the OS allowed it."""
    try:
        child = subprocess.Popen(sleeper_command(3), creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB)
        return {"started": True, "pid": child.pid}
    except OSError as exc:
        return {"started": False, "winerror": getattr(exc, "winerror", None)}


def return_unserialisable() -> Any:
    """Return something JSON cannot carry: the worker must report a protocol error, not crash."""
    return {1, 2, 3}


def return_large_text(size: int) -> str:
    """Return a long string so the supervisor's message-size cap is exceeded."""
    return "x" * size


def hang_intake(path: str, file_type: str, limits: dict[str, int]) -> None:
    """Stand-in for the intake open-test (same arguments) that never returns: a hung parser (06 P7)."""
    while True:
        time.sleep(0.2)

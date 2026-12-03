"""M1-AC8: hard timeout, no orphan children, memory cap, crash classification, silent worker, responsive supervisor.

Windows only (ADR-19: the POSIX branch is specified but untested on this machine). Limits are short on purpose.
"""

import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from app import isolation
from app.isolation import IsolatedResult, run_isolated

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Job Object isolation is Windows-only as tested")

TARGETS = "tests.support.worker_targets"
DEADLINE_S = 3.0
MEMORY_CAP_MB = 200


def run(function: str, *args: object, deadline_s: float = DEADLINE_S, **options: object) -> IsolatedResult:
    """Run one stand-in target in the isolated worker with the short test limits."""
    limits = {"deadline_s": deadline_s, "memory_cap_mb": MEMORY_CAP_MB, **options}
    return run_isolated(f"{TARGETS}:{function}", args, **limits)  # type: ignore[arg-type]


def pids_from(path: Path) -> list[int]:
    """Process ids a target recorded (worker first, then any child)."""
    return [int(part) for part in path.read_text(encoding="utf-8").split(",")]


def alive(pid: int) -> bool:
    """True if the process still exists and is not a zombie."""
    return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE


def test_m1_ac8_normal_result_returned() -> None:
    result = run("echo", {"pages": 2})
    assert result == IsolatedResult(ok=True, value={"pages": 2}, error_code=None, exit_code=None)


def test_m1_ac8_hung_worker_killed_at_deadline(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid.txt"
    started = time.monotonic()
    result = run("hang", str(pid_file), deadline_s=2.0)
    elapsed = time.monotonic() - started
    assert (result.ok, result.error_code) == (False, "extraction_timeout")
    assert elapsed < 2.0 + 3.0, "kill and join must finish promptly after the deadline"
    assert not alive(pids_from(pid_file)[0])


def test_m1_ac8_no_orphan_grandchild(tmp_path: Path) -> None:
    """The Windows leak case: terminating only the worker leaves its child running; the Job Object must not."""
    pid_file = tmp_path / "pids.txt"
    result = run("spawn_child_and_hang", str(pid_file), deadline_s=2.5)
    worker_pid, child_pid = pids_from(pid_file)
    assert result.error_code == "extraction_timeout"
    time.sleep(0.5)
    assert not alive(worker_pid)
    assert not alive(child_pid)


def test_m1_ac8_memory_hog_classified() -> None:
    result = run("hog_memory", deadline_s=10.0)
    assert (result.ok, result.error_code) == (False, "worker_memory_exceeded")


@pytest.mark.parametrize("exit_code", [3, 0])
def test_m1_ac8_exit_without_result_is_a_crash_with_exit_code(exit_code: int) -> None:
    result = run("exit_without_result", exit_code)
    assert (result.ok, result.error_code, result.exit_code) == (False, "worker_crashed", exit_code)


def test_m1_ac8_exception_in_target_is_a_crash_without_its_message() -> None:
    result = run("raise_error")
    assert (result.ok, result.error_code) == (False, "worker_crashed")
    assert "CANARY" not in repr(result)


def test_m1_ac8_worker_output_never_reaches_logs(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    result = run("print_canary", "CANARY-worker-output-MRN123456")
    captured = capfd.readouterr()
    assert result.ok
    assert "CANARY" not in captured.out + captured.err
    assert "CANARY" not in caplog.text


def test_m1_ac8_supervisor_stays_responsive_while_waiting(tmp_path: Path) -> None:
    """While a hung worker is awaited, other threads keep running: the wait never blocks the process."""
    outcome: list[IsolatedResult] = []
    waiter = threading.Thread(target=lambda: outcome.append(run("hang", str(tmp_path / "p.txt"), deadline_s=2.0)))
    waiter.start()
    gaps = []
    last = time.monotonic()
    while waiter.is_alive():
        time.sleep(0.05)
        now = time.monotonic()
        gaps.append(now - last)
        last = now
    waiter.join()
    assert outcome[0].error_code == "extraction_timeout"
    assert len(gaps) > 20
    assert max(gaps) < 0.5


def test_m1_ac8_worker_error_codes_are_a_closed_set() -> None:
    """The supervisor only ever reports codes from the ADR-19 table."""
    assert isolation.WORKER_REPORTABLE_CODES == {"worker_memory_exceeded", "worker_crashed", "worker_protocol_error"}

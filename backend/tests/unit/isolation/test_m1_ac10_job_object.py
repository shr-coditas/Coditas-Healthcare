"""M1-AC10: the Job Object contract of ADR-19, tested step by step.

`run_isolated` is built from small steps (create job, start worker, assign, go, wait, release) so each rule can be
checked on its own without test hooks in production code.
"""

import sys
import time
from pathlib import Path
from typing import Any

import psutil
import pytest

from app import isolation
from app.isolation import IsolatedResult, WorkerHandle, parse_message, run_isolated

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Job Object isolation is Windows-only as tested")

TARGETS = "tests.support.worker_targets"
MB = 1024 * 1024


def step_up(function: str, *args: Any, active_process_limit: int = 3) -> WorkerHandle:
    """Create a job and start a worker in it, but do NOT assign or send `go`."""
    from app import win_job

    job = win_job.create_job(200 * MB, active_process_limit)
    return isolation.start_worker(f"{TARGETS}:{function}", args, {}, job)


def finish(handle: WorkerHandle) -> IsolatedResult:
    """Send go, wait for the outcome, then release the worker and its job."""
    try:
        isolation.send_go(handle)
        return isolation.wait_for_outcome(handle, 10.0, isolation.DEFAULT_MAX_MESSAGE_BYTES)
    finally:
        isolation.release(handle)


def run(function: str, *args: Any, **options: Any) -> IsolatedResult:
    """Run one target through the full `run_isolated` path."""
    return run_isolated(f"{TARGETS}:{function}", args, deadline_s=10.0, memory_cap_mb=200, **options)


def test_m1_ac10_nothing_runs_before_go(tmp_path: Path) -> None:
    marker = tmp_path / "marker.txt"
    handle = step_up("write_marker", str(marker))
    try:
        time.sleep(1.5)  # long enough for a worker that ignored the handshake to have run
        assert psutil.pid_exists(handle.process.pid)
        assert not marker.exists()
    finally:
        isolation.release(handle)


def test_m1_ac10_assigned_to_job_before_go(tmp_path: Path) -> None:
    from app import win_job

    marker = tmp_path / "marker.txt"
    handle = step_up("write_marker", str(marker))
    try:
        assert handle.job is not None
        assert not win_job.is_pid_in_job(handle.job, handle.process.pid)
        isolation.assign_to_job(handle)
        assert win_job.is_pid_in_job(handle.job, handle.process.pid)
        assert not marker.exists(), "assignment must happen before the worker is allowed to do anything"
        assert finish(handle).ok
        assert marker.exists()
    finally:
        isolation.release(handle)


def test_m1_ac10_parsers_not_loaded_before_the_target_runs() -> None:
    result = run("report_loaded_parsers")
    assert result.ok
    assert result.value == {name: False for name in ("pymupdf", "fitz", "PIL", "sqlalchemy", "psycopg", "httpx")}


def test_m1_ac10_assignment_failure_fails_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from app import win_job

    marker = tmp_path / "marker.txt"
    started: list[WorkerHandle] = []
    original_start = isolation.start_worker

    def recording_start(*args: Any, **kwargs: Any) -> WorkerHandle:
        started.append(original_start(*args, **kwargs))
        return started[-1]

    def refuse(job: int, pid: int) -> None:
        raise OSError(5, "AssignProcessToJobObject")

    monkeypatch.setattr(isolation, "start_worker", recording_start)
    monkeypatch.setattr(win_job, "assign_pid", refuse)
    result = run("write_marker", str(marker))
    time.sleep(0.5)
    assert (result.ok, result.error_code) == (False, "worker_isolation_unavailable")
    assert not marker.exists(), "nothing may run unconfined"
    assert not psutil.pid_exists(started[0].process.pid)


def test_m1_ac10_process_limit_blocks_an_extra_child_but_allows_the_allowed_ones() -> None:
    """Limit 3 = the worker plus two children; a third child must fail (Windows error 1816)."""
    result = run("start_children", 3)
    assert result.ok
    assert all(outcome["earlier_alive"] for outcome in result.value), "precondition: no child exited early"
    started = [outcome["started"] for outcome in result.value]
    assert started == [True, True, False]
    assert result.value[2]["winerror"] == 1816


def test_m1_ac10_worker_cannot_break_away_from_the_job() -> None:
    result = run("try_breakaway_child")
    assert result.ok
    assert result.value["started"] is False


def test_m1_ac10_pipe_break_without_result_is_a_crash_with_exit_code() -> None:
    result = run("exit_without_result", 0)
    assert (result.error_code, result.exit_code) == ("worker_crashed", 0)


def test_m1_ac10_normal_exit_after_result_is_not_a_crash() -> None:
    result = run("echo", "done")
    assert (result.ok, result.value, result.error_code) == (True, "done", None)


def test_m1_ac10_unserialisable_result_is_a_protocol_error() -> None:
    result = run("return_unserialisable")
    assert (result.ok, result.error_code) == (False, "worker_protocol_error")


def test_m1_ac10_oversize_message_is_a_protocol_error_and_never_passed_on() -> None:
    result = run_isolated(
        f"{TARGETS}:return_large_text", (50_000,), deadline_s=10.0, memory_cap_mb=200, max_message_bytes=1_000
    )
    assert (result.ok, result.error_code, result.value) == (False, "worker_protocol_error", None)


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"not json", id="not-json"),
        pytest.param(b"[]", id="list-not-object"),
        pytest.param(b'"result"', id="bare-string"),
        pytest.param(b'{"kind": "bogus"}', id="unknown-kind"),
        pytest.param(b'{"kind": "error"}', id="error-without-code"),
        pytest.param(b'{"kind": "error", "code": "extraction_timeout"}', id="code-only-supervisor-may-use"),
        pytest.param(b'{"kind": "error", "code": "anything-the-worker-likes"}', id="free-text-code"),
        pytest.param(b"[" * 100_000, id="deeply-nested"),
        pytest.param(b"\xff\xfe\x00", id="invalid-utf8"),
    ],
)
def test_m1_ac10_malformed_messages_are_protocol_errors(raw: bytes) -> None:
    result = parse_message(raw)
    assert (result.ok, result.error_code, result.value) == (False, "worker_protocol_error", None)


def test_m1_ac10_valid_messages_parse() -> None:
    assert parse_message(b'{"kind": "result", "value": [1, 2]}') == IsolatedResult(ok=True, value=[1, 2])
    assert parse_message(b'{"kind": "error", "code": "worker_memory_exceeded"}').error_code == "worker_memory_exceeded"


def test_m1_ac10_worker_environment_is_scrubbed(monkeypatch: pytest.MonkeyPatch) -> None:
    """No DB URL, API key, proxy or credentials reach the worker; only the allowlist and explicit extras do."""
    for name in ("DATABASE_URL", "GROQ_API_KEY", "HTTPS_PROXY", "POSTGRES_PASSWORD", "SOME_SECRET"):
        monkeypatch.setenv(name, "CANARY-secret")
    result = run("report_environment", extra_env={"TESSERACT_CMD": "C:/tess/tesseract.exe"})
    assert result.ok
    assert not {"DATABASE_URL", "GROQ_API_KEY", "HTTPS_PROXY", "POSTGRES_PASSWORD", "SOME_SECRET"} & set(result.value)
    assert "CANARY-secret" not in repr(result.value)
    assert result.value["TESSERACT_CMD"] == "C:/tess/tesseract.exe"


def test_m1_ac10_parent_environment_is_restored_after_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOME_SECRET", "kept")
    run("echo", 1)
    import os

    assert os.environ["SOME_SECRET"] == "kept"

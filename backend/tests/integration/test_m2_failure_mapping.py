"""M2-AC6 / AC11 (supervisor side): every failure of the extraction stage ends in a typed code and a stage event.

Uses fake worker targets through the REAL isolation layer (spawned, confined worker), so timeouts, crashes and memory
caps are the real thing; only the extraction itself is faked.
"""

import logging
import time
from pathlib import Path

import psutil
import pytest
from sqlalchemy import text

from app.pipeline import supervisor
from tests.support.api_env import ApiEnv, log_text, queue_run
from tests.support.supervisor_env import (
    SHORT_DEADLINE_S,
    SMALL_MEMORY_CAP_MB,
    assert_trace_invariants,
    event_rows,
    process,
    run_row,
)

pytestmark = pytest.mark.db

CANARIES = ["CANARY-SMUGGLED-TEXT", "CANARY free text", "CANARY-exception-message-Jane-Doe"]

# (fake target, settings overrides, expected run error_code)
CASES = [
    pytest.param("ocr_unavailable", {}, "ocr_unavailable", id="ocr_unavailable"),
    pytest.param("extraction_failed", {}, "extraction_failed", id="extraction_failed"),
    pytest.param("crash", {}, "worker_crashed", id="worker_crashed_exit"),
    pytest.param("raise_with_canary", {}, "worker_crashed", id="worker_crashed_exception"),
    pytest.param(
        "hog_memory", {"extraction_memory_cap_mb": SMALL_MEMORY_CAP_MB}, "worker_memory_exceeded", id="memory"
    ),
    pytest.param("hang", {"extraction_deadline_s": SHORT_DEADLINE_S}, "extraction_timeout", id="timeout"),
    pytest.param("unknown_failure_code", {}, "worker_protocol_error", id="protocol_unknown_failure_code"),
    pytest.param("with_text_field", {}, "worker_protocol_error", id="protocol_text_field"),
    pytest.param("with_text_in_page", {}, "worker_protocol_error", id="protocol_text_in_page"),
    pytest.param("with_text_in_warning", {}, "worker_protocol_error", id="protocol_text_in_warning"),
    pytest.param("with_text_in_ocr_version", {}, "worker_protocol_error", id="protocol_text_in_ocr_version"),
    pytest.param("page_count_mismatch", {}, "worker_protocol_error", id="protocol_page_count"),
    pytest.param("confidence_out_of_range", {}, "worker_protocol_error", id="protocol_confidence"),
    pytest.param("not_a_dict", {}, "worker_protocol_error", id="protocol_not_a_dict"),
    pytest.param("missing_ok_flag", {}, "worker_protocol_error", id="protocol_missing_ok"),
    pytest.param("string_ok_flag", {}, "worker_protocol_error", id="protocol_string_ok"),
    pytest.param("unserialisable", {}, "worker_protocol_error", id="protocol_unserialisable"),
]


@pytest.mark.parametrize(("target", "overrides", "code"), CASES)
def test_m2_failure_is_typed_and_traced(
    api_env: ApiEnv, caplog: pytest.LogCaptureFixture, target: str, overrides: dict[str, object], code: str
) -> None:
    queued = queue_run(api_env)
    with caplog.at_level(logging.DEBUG):
        assert process(api_env, target, **overrides) is True

    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"]) == ("failed", code)
    assert run["current_stage"] == "text_extraction", "the stage that failed stays named on the run"
    assert run["started_at"] is not None and run["finished_at"] is not None
    assert run["extraction_summary"] is None
    assert "versions" not in run["config_snapshot"], "no Tesseract version is recorded for a failed stage"

    events = event_rows(api_env, queued.run_id)
    [event] = events
    assert (event["event_type"], event["name"], event["outcome"], event["error_code"]) == (
        "stage",
        "text_extraction",
        "error",
        code,
    )
    assert event["duration_ms"] >= 0
    assert_trace_invariants(events)
    assert events[-1]["error_code"] == run["error_code"], "OBS-AC7: the last event carries the run's error code"

    logs = log_text(caplog.records)
    for canary in CANARIES:
        assert canary not in logs
    assert code in logs, "the failure code is logged"


def test_m2_ac6_timeout_kills_the_worker_within_the_deadline_and_leaves_no_process(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    started = time.monotonic()
    process(api_env, "hang", extraction_deadline_s=SHORT_DEADLINE_S)
    elapsed = time.monotonic() - started
    assert elapsed < SHORT_DEADLINE_S + 2, "terminated by kill within deadline + 2 s"
    assert run_row(api_env, queued.run_id)["error_code"] == "extraction_timeout"
    pid = int((api_env.settings.originals_dir / f"{queued.storage_key}.pid").read_text(encoding="utf-8"))
    assert not psutil.pid_exists(pid)


def test_m2_ac6_timeout_leaves_no_orphan_child_process(api_env: ApiEnv) -> None:
    """The Windows leak case: the worker's OCR-like child must die with it."""
    queued = queue_run(api_env)
    process(api_env, "hang_with_child", extraction_deadline_s=SHORT_DEADLINE_S)
    assert run_row(api_env, queued.run_id)["error_code"] == "extraction_timeout"
    pid_file = Path(api_env.settings.originals_dir / f"{queued.storage_key}.pid")
    worker_pid, child_pid = (int(part) for part in pid_file.read_text(encoding="utf-8").split(","))
    for pid in (worker_pid, child_pid):
        alive = psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        assert not alive, "no worker or child process may remain after the kill"


def test_m2_ac11_ocr_unavailable_is_a_typed_failure_without_a_tesseract_version(api_env: ApiEnv) -> None:
    """A worker that reports Tesseract unusable fails the run `ocr_unavailable`; no version is claimed."""
    queued = queue_run(api_env)
    process(api_env, "ocr_unavailable", tesseract_cmd="C:/does/not/exist/tesseract.exe")
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"]) == ("failed", "ocr_unavailable")
    assert "versions" not in run["config_snapshot"]
    assert "does/not/exist" not in str(run["config_snapshot"]), "the configured path is not copied into the snapshot"


def test_m2_a_failed_run_does_not_stop_the_next_one(api_env: ApiEnv) -> None:
    first = queue_run(api_env)
    second = queue_run(api_env)
    process(api_env, "crash")
    process(api_env, "valid")
    assert run_row(api_env, first.run_id)["error_code"] == "worker_crashed"
    assert run_row(api_env, second.run_id)["status"] == "completed"


# ---------------------------------------------------------------- the supervisor's own failures


def test_m2_supervisor_error_after_claim_marks_the_run_failed_and_loop_continues(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = queue_run(api_env)
    healthy = queue_run(api_env)

    def explode(claimed: object, settings: object) -> None:
        raise RuntimeError("CANARY-exception-message-Jane-Doe")

    monkeypatch.setattr(supervisor, "run_worker", explode)
    with caplog.at_level(logging.DEBUG):
        assert process(api_env) is True
    run = run_row(api_env, broken.run_id)
    assert (run["status"], run["error_code"]) == ("failed", "extraction_failed")
    [event] = event_rows(api_env, broken.run_id)
    assert (event["outcome"], event["error_code"]) == ("error", "extraction_failed")
    assert "CANARY" not in log_text(caplog.records)
    assert "runtimeerror" in log_text(caplog.records), "the error type (only) is logged"

    monkeypatch.undo()
    assert process(api_env) is True
    assert run_row(api_env, healthy.run_id)["status"] == "completed"


def test_m2_error_while_storing_the_result_still_ends_in_failed_extraction_failed(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued = queue_run(api_env)

    def explode(*args: object, **kwargs: object) -> bool:
        raise RuntimeError("db write failed")

    monkeypatch.setattr(supervisor, "store_success", explode)
    process(api_env, "valid")
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"], run["extraction_summary"]) == ("failed", "extraction_failed", None)
    [event] = event_rows(api_env, queued.run_id)
    assert (event["outcome"], event["error_code"]) == ("error", "extraction_failed")
    assert_trace_invariants([event])


def test_m2_a_run_that_is_no_longer_running_is_left_alone_by_a_late_result(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If something else already ended the run (a future sweeper), the late result changes nothing and adds no event."""
    queued = queue_run(api_env)
    original = supervisor.run_worker

    def finish_elsewhere_then_run(claimed: supervisor.ClaimedRun, settings: object) -> object:
        with api_env.engine.begin() as connection:
            connection.execute(
                text("UPDATE processing_runs SET status = 'failed', error_code = 'interrupted' WHERE id = :i"),
                {"i": queued.run_id},
            )
        return original(claimed, settings)  # type: ignore[arg-type]

    monkeypatch.setattr(supervisor, "run_worker", finish_elsewhere_then_run)
    process(api_env, "valid")
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"], run["extraction_summary"]) == ("failed", "interrupted", None)
    assert event_rows(api_env, queued.run_id) == []

"""M2-AC8: run lifecycle is visible: queued, running(text_extraction), completed(done); events with durations."""

import json
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from app import isolation
from app.isolation import IsolatedResult
from app.pipeline import supervisor
from tests.support.api_env import ApiEnv, queue_run
from tests.support.fake_extract_targets import contract
from tests.support.supervisor_env import (
    assert_trace_invariants,
    event_rows,
    factory_for,
    process,
    run_row,
    settings_for,
)

pytestmark = pytest.mark.db

CANARY_KEY = "gsk_CANARY_KEY_0123456789"


def test_m2_ac8_queued_run_completes_with_summary_and_one_stage_event(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    before = run_row(api_env, queued.run_id)
    assert (before["status"], before["current_stage"], before["started_at"]) == ("queued", None, None)

    assert process(api_env, "valid") is True

    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["current_stage"], run["error_code"]) == ("completed", "done", None)
    assert run["started_at"] is not None
    assert run["finished_at"] is not None
    assert run["finished_at"] >= run["started_at"]
    assert run["extraction_summary"] == {
        "page_count": 1,
        "pages": [
            {
                "page_no": 1,
                "text_source": "pdf_text",
                "ocr_confidence": None,
                "line_count": 12,
                "word_count": 40,
                "rotation_corrected": 0,
                "warnings": [],
                "duration_ms": 7,
            }
        ],
        "warnings": [],
        "ocr": None,
    }
    [event] = event_rows(api_env, queued.run_id)
    assert (event["seq"], event["parent_seq"], event["event_type"], event["name"]) == (
        1,
        None,
        "stage",
        "text_extraction",
    )
    assert (event["outcome"], event["error_code"], event["attempt"], event["detail"]) == ("ok", None, 1, {})
    assert event["duration_ms"] >= 0
    assert_trace_invariants([event])


def test_m2_ac8_run_is_running_in_text_extraction_while_the_worker_works(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued = queue_run(api_env)
    seen: dict[str, Any] = {}

    def observe(claimed: Any, settings: Any) -> IsolatedResult:
        seen["run"] = run_row(api_env, queued.run_id)
        seen["events"] = event_rows(api_env, queued.run_id)
        return IsolatedResult(ok=True, value=contract())

    monkeypatch.setattr(supervisor, "run_worker", observe)
    assert process(api_env) is True
    assert (seen["run"]["status"], seen["run"]["current_stage"]) == ("running", "text_extraction")
    assert seen["run"]["started_at"] is not None
    assert seen["run"]["finished_at"] is None
    assert seen["events"] == [], "the stage row is inserted when the stage ends, not when it starts"
    assert run_row(api_env, queued.run_id)["status"] == "completed"


def test_m2_ac8_ocr_run_records_summary_and_tesseract_version_in_snapshot(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    assert process(api_env, "valid_ocr")
    run = run_row(api_env, queued.run_id)
    summary = run["extraction_summary"]
    assert summary["ocr"] == {"engine": "tesseract", "version": "5.3.3.20231005"}
    assert [p["text_source"] for p in summary["pages"]] == ["ocr", "ocr"]
    assert summary["pages"][0]["rotation_corrected"] == 90
    assert summary["warnings"] == ["rotation_corrected"]
    assert run["config_snapshot"]["versions"] == {"tesseract": "5.3.3.20231005"}


def test_m2_ac8_snapshot_keeps_intake_entries_adds_limits_and_has_no_secrets(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    settings = settings_for(api_env, "valid", groq_api_key=SecretStr(CANARY_KEY), tesseract_cmd="")
    assert supervisor.process_next(factory_for(api_env), settings)
    snapshot = run_row(api_env, queued.run_id)["config_snapshot"]
    assert snapshot["git_sha"] == "test"  # the intake-time entry survives
    assert snapshot["extraction_limits"] == {
        "extraction_deadline_s": 20.0,
        "extraction_memory_cap_mb": 512,
        "ocr_page_timeout_s": 20.0,
        "render_dpi": 300,
        "max_render_pixels": 25_000_000,
        "sparse_text_min_chars": 30,
    }
    assert snapshot["trace_schema_version"] == 2
    assert snapshot["versions"] == {"tesseract": None}  # a text-layer-only document used no OCR
    assert CANARY_KEY not in json.dumps(snapshot)


def test_m2_ac8_worker_receives_path_type_limits_and_a_scrubbed_environment(api_env: ApiEnv) -> None:
    """The fake `reports_limits` target fails the run unless it got exactly the configured limits and TESSERACT_CMD."""
    queued = queue_run(api_env)
    overrides = {
        "render_dpi": 123,
        "max_render_pixels": 4567,
        "sparse_text_min_chars": 8,
        "ocr_page_timeout_s": 9.5,
        "tesseract_cmd": "C:/fake/tesseract.exe",
    }
    assert process(api_env, "reports_limits", **overrides)
    assert run_row(api_env, queued.run_id)["status"] == "completed"


def test_m2_ac8_empty_queue_processes_nothing(api_env: ApiEnv) -> None:
    assert process(api_env) is False
    assert event_rows_all(api_env) == 0


def event_rows_all(env: ApiEnv) -> int:
    """How many trace rows exist at all."""
    with env.engine.connect() as connection:
        return int(connection.execute(text("SELECT count(*) FROM agent_events")).scalar_one())


def test_m2_ac8_runs_are_processed_one_at_a_time_oldest_first(api_env: ApiEnv) -> None:
    first = queue_run(api_env)
    second = queue_run(api_env)
    assert process(api_env) and process(api_env)
    assert process(api_env) is False
    started = [run_row(api_env, q.run_id)["started_at"] for q in (first, second)]
    finished = [run_row(api_env, q.run_id)["finished_at"] for q in (first, second)]
    assert finished[0] <= started[1], "no overlap: concurrency is 1"
    assert all(run_row(api_env, q.run_id)["status"] == "completed" for q in (first, second))


def test_m2_ac8_isolation_unavailable_marks_the_run_failed(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    queued = queue_run(api_env)
    monkeypatch.setattr(
        supervisor, "run_isolated", lambda *a, **k: isolation.failure(isolation.WORKER_ISOLATION_UNAVAILABLE)
    )
    assert process(api_env)
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"]) == ("failed", "worker_isolation_unavailable")
    [event] = event_rows(api_env, queued.run_id)
    assert (event["outcome"], event["error_code"]) == ("error", "worker_isolation_unavailable")

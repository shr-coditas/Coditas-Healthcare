"""M2 supervisor, no DB and no process: result mapping, limits and snapshot contents, the loop's error handling."""

import json
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app import isolation
from app.core.config import Settings
from app.isolation import IsolatedResult
from app.pipeline import supervisor
from app.pipeline.extraction_result import ExtractionSuccess
from app.pipeline.supervisor import (
    Supervisor,
    claim_snapshot_additions,
    interpret_result,
    pipeline_limits,
    worker_limits,
)
from tests.support.fake_extract_targets import contract

BACKEND_DIR = Path(__file__).resolve().parents[2]
CANARY_KEY = "gsk_CANARY_KEY_0123456789"
CANARY_PASSWORD = "CANARY-DB-PASSWORD"


def test_m2_settings_defaults_match_the_spec() -> None:
    settings = Settings()
    assert settings.extraction_deadline_s == 120
    assert settings.extraction_memory_cap_mb == 1024
    assert settings.ocr_page_timeout_s == 20
    assert settings.render_dpi == 300
    assert settings.max_render_pixels == 25_000_000
    assert settings.sparse_text_min_chars == 30
    assert settings.worker_target == "app.worker.extract:extract_document"
    assert settings.supervisor_poll_interval_s > 0


def test_m2_tesseract_cmd_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESSERACT_CMD", "C:/tools/tesseract.exe")
    assert Settings().tesseract_cmd == "C:/tools/tesseract.exe"


def test_m2_worker_limits_are_exactly_the_five_documented_keys() -> None:
    settings = Settings(tesseract_cmd="C:/t.exe", render_dpi=200)
    assert worker_limits(settings) == {
        "render_dpi": 200,
        "max_render_pixels": 25_000_000,
        "sparse_text_min_chars": 30,
        "ocr_page_timeout_s": 20.0,
        "tesseract_cmd": "C:/t.exe",
    }


def test_m2_snapshot_additions_have_limits_and_no_secrets_or_paths() -> None:
    settings = Settings(
        groq_api_key=SecretStr(CANARY_KEY),
        database_url=f"postgresql+psycopg://u:{CANARY_PASSWORD}@127.0.0.1:5434/x",
        tesseract_cmd="C:/Users/someone/tesseract.exe",
        storage_dir=Path("C:/Users/someone/storage"),
    )
    additions = claim_snapshot_additions(settings)
    dumped = json.dumps(additions)
    assert set(additions) == {"extraction_limits", "trace_schema_version"}
    assert additions["extraction_limits"] == pipeline_limits(settings)
    assert additions["trace_schema_version"] == 2
    for secret in (CANARY_KEY, CANARY_PASSWORD, "someone", "tesseract.exe"):
        assert secret not in dumped


def test_m2_ok_answer_becomes_a_validated_success() -> None:
    outcome = interpret_result(IsolatedResult(ok=True, value=contract()))
    assert isinstance(outcome.success, ExtractionSuccess)
    assert outcome.error_code is None


@pytest.mark.parametrize(
    "code",
    [
        isolation.EXTRACTION_TIMEOUT,
        isolation.WORKER_CRASHED,
        isolation.WORKER_MEMORY_EXCEEDED,
        isolation.WORKER_ISOLATION_UNAVAILABLE,
        isolation.WORKER_PROTOCOL_ERROR,
    ],
)
def test_m2_isolation_failures_pass_through_with_their_code(code: str) -> None:
    outcome = interpret_result(IsolatedResult(ok=False, error_code=code))
    assert (outcome.success, outcome.error_code) == (None, code)


@pytest.mark.parametrize("code", [None, "", "something_new", "CANARY free text"])
def test_m2_unknown_isolation_code_is_a_protocol_error(code: str | None) -> None:
    assert interpret_result(IsolatedResult(ok=False, error_code=code)).error_code == "worker_protocol_error"


@pytest.mark.parametrize("code", ["ocr_unavailable", "extraction_failed"])
def test_m2_worker_failure_answers_map_to_their_code(code: str) -> None:
    assert interpret_result(IsolatedResult(ok=True, value={"ok": False, "code": code})).error_code == code


@pytest.mark.parametrize("value", [None, [], {"ok": True}, {"ok": False, "code": "worker_crashed"}, contract(text="x")])
def test_m2_malformed_ok_answer_is_a_protocol_error(value: Any) -> None:
    assert interpret_result(IsolatedResult(ok=True, value=value)).error_code == "worker_protocol_error"


def test_m2_importing_the_app_does_not_start_the_supervisor() -> None:
    """The thread starts in the lifespan only, never as an import side effect."""
    code = "import threading, app.main; print([t.name for t in threading.enumerate()])"
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, capture_output=True, text=True, check=True)
    assert "extraction-supervisor" not in done.stdout


class RaisingFactory:
    """A session factory whose sessions cannot be opened."""

    def __call__(self) -> Any:
        raise RuntimeError("CANARY-exception-message")


def test_m2_tick_survives_any_exception_and_logs_only_the_type(caplog: pytest.LogCaptureFixture) -> None:
    runner = Supervisor(Settings(), RaisingFactory())  # type: ignore[arg-type]
    with caplog.at_level("ERROR"):
        assert runner.tick() is False
        assert runner.tick() is False
    text = "\n".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert "runtimeerror" in text
    assert "CANARY" not in text


def test_m2_loop_keeps_going_after_an_error_and_stops_on_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}
    third_call = threading.Event()

    def flaky(factory: Any, settings: Settings) -> bool:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("boom")
        if calls["count"] == 3:
            third_call.set()
        return False

    monkeypatch.setattr(supervisor, "process_next", flaky)
    runner = Supervisor(Settings(supervisor_poll_interval_s=0.01), None)  # type: ignore[arg-type]
    runner.start()
    assert third_call.wait(5), "the loop must continue after the first call raised"
    assert runner.is_running()
    assert runner.stop(timeout_s=5) is True
    assert not runner.is_running()
    assert runner.thread.daemon


def test_m2_a_busy_tick_does_not_wait_the_poll_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    """After processing a run the loop looks for the next one immediately instead of sleeping."""
    results = iter([True, True, True, False])
    seen = threading.Event()
    count = {"n": 0}

    def busy(factory: Any, settings: Settings) -> bool:
        count["n"] += 1
        outcome = next(results, False)
        if count["n"] >= 4:
            seen.set()
        return outcome

    monkeypatch.setattr(supervisor, "process_next", busy)
    runner = Supervisor(Settings(supervisor_poll_interval_s=30.0), None)  # type: ignore[arg-type]
    runner.start()
    assert seen.wait(5), "three back-to-back runs must not wait 30 s between them"
    assert runner.stop(timeout_s=5)

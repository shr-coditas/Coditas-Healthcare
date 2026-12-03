"""M2: the supervisor thread starts with the app (lifespan), stops with it, and keeps the API responsive."""

import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.pipeline.supervisor import Supervisor
from tests.support.api_env import ApiEnv, queue_run
from tests.support.supervisor_env import event_rows, factory_for, run_row, settings_for

pytestmark = pytest.mark.db

WAIT_S = 30.0


def install_real_supervisor(env: ApiEnv, monkeypatch: pytest.MonkeyPatch, target: str, **overrides: object) -> Settings:
    """Make the app lifespan start a REAL supervisor on the test DB with a fake worker target."""
    settings = settings_for(env, target, **overrides)
    app.dependency_overrides[get_settings] = lambda: settings

    def start(given: Settings) -> Supervisor:
        supervisor = Supervisor(given, factory_for(env))
        supervisor.start()
        return supervisor

    monkeypatch.setattr("app.main.start_supervisor", start)
    return settings


def wait_for(condition: Callable[[], bool], seconds: float = WAIT_S) -> bool:
    """Poll until the condition holds or time runs out."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.1)
    return condition()


def test_m2_lifespan_starts_the_thread_and_shutdown_stops_it(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    install_real_supervisor(api_env, monkeypatch, "valid")
    with TestClient(app) as client:
        supervisor = app.state.supervisor
        assert supervisor.is_running()
        assert supervisor.thread.daemon
        assert client.get("/health").status_code == 200
    started = time.monotonic()
    assert not supervisor.is_running()
    assert time.monotonic() - started < 1.0


def test_m2_the_plain_test_client_never_starts_a_thread(api_env: ApiEnv) -> None:
    """`TestClient(app)` without a `with` block runs no lifespan, so no supervisor exists."""
    assert api_env.client.get("/health").status_code == 200
    assert getattr(app.state, "supervisor", None) is None or not app.state.supervisor.is_running()


def test_m2_running_app_processes_a_queued_run_end_to_end(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    queued = queue_run(api_env)
    install_real_supervisor(api_env, monkeypatch, "valid_ocr")
    with TestClient(app) as client:
        assert wait_for(lambda: client.get(f"/runs/{queued.run_id}").json()["status"] == "completed")
        body = client.get(f"/runs/{queued.run_id}").json()
        assert body["current_stage"] == "done"
        assert body["extraction_summary"]["page_count"] == 2
        [event] = client.get(f"/runs/{queued.run_id}/events").json()
        assert (event["name"], event["outcome"]) == ("text_extraction", "ok")
        document = client.get(f"/documents/{queued.document_id}").json()
        assert (document["status"], document["current_stage"]) == ("completed", "done")
    assert run_row(api_env, queued.run_id)["config_snapshot"]["versions"] == {"tesseract": "5.3.3.20231005"}


def test_m2_a_run_queued_while_the_app_is_up_is_picked_up_and_runs_are_serial(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_real_supervisor(api_env, monkeypatch, "valid")
    with TestClient(app):
        runs = [queue_run(api_env) for _ in range(3)]
        assert wait_for(lambda: all(run_row(api_env, r.run_id)["status"] == "completed" for r in runs))
    rows = [run_row(api_env, r.run_id) for r in runs]
    ordered = sorted(rows, key=lambda row: row["started_at"])
    for earlier, later in zip(ordered, ordered[1:], strict=False):
        assert earlier["finished_at"] <= later["started_at"], "concurrency is 1: no two runs overlap"
    assert all(len(event_rows(api_env, r.run_id)) == 1 for r in runs)


def test_m2_ac9_api_stays_responsive_while_the_supervisor_handles_a_hung_worker(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M1-AC9 re-run against the real supervisor: during a hung extraction, /health and the run API answer in < 1 s."""
    queued = queue_run(api_env)
    install_real_supervisor(api_env, monkeypatch, "hang", extraction_deadline_s=4.0)
    with TestClient(app) as client:
        assert wait_for(lambda: run_row(api_env, queued.run_id)["status"] == "running")
        for path in ("/health", f"/runs/{queued.run_id}", "/documents"):
            begin = time.monotonic()
            assert client.get(path).status_code == 200
            assert time.monotonic() - begin < 1.0, path
        assert run_row(api_env, queued.run_id)["status"] == "running", "the checks ran while the worker was hung"
        assert wait_for(lambda: run_row(api_env, queued.run_id)["status"] == "failed")
    assert run_row(api_env, queued.run_id)["error_code"] == "extraction_timeout"


def test_m2_shutdown_while_idle_is_prompt_even_with_a_long_poll_interval(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_real_supervisor(api_env, monkeypatch, "valid", supervisor_poll_interval_s=30.0)
    begin = time.monotonic()
    with TestClient(app):
        time.sleep(0.3)
    assert time.monotonic() - begin < 5.0, "stop wakes the idle wait instead of sleeping out the interval"

"""M2 API: `GET /runs/{id}`, `GET /runs/{id}/events`, and the document object's new `run_id` / `current_stage`."""

import uuid

import pytest
from sqlalchemy import text

from tests.support import documents
from tests.support.api_env import ApiEnv, post_file, queue_run
from tests.support.supervisor_env import process

pytestmark = pytest.mark.db

RUN_KEYS = {
    "id",
    "document_id",
    "status",
    "current_stage",
    "error_code",
    "started_at",
    "finished_at",
    "extraction_summary",
}
EVENT_KEYS = {
    "seq",
    "parent_seq",
    "event_type",
    "name",
    "outcome",
    "error_code",
    "attempt",
    "duration_ms",
    "input_tokens",
    "output_tokens",
    "detail",
    "created_at",
}
PRIVATE_KEYS = {"sha256", "storage_key", "config_snapshot", "text"}


def test_m2_run_queued_shape(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    response = api_env.client.get(f"/runs/{queued.run_id}")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == RUN_KEYS
    assert body["id"] == str(queued.run_id)
    assert body["document_id"] == str(queued.document_id)
    assert (body["status"], body["current_stage"], body["error_code"]) == ("queued", None, None)
    assert (body["started_at"], body["finished_at"], body["extraction_summary"]) == (None, None, None)


def test_m2_run_completed_shape_has_summary_and_no_text(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "valid_ocr")
    body = api_env.client.get(f"/runs/{queued.run_id}").json()
    assert set(body) == RUN_KEYS
    assert (body["status"], body["current_stage"], body["error_code"]) == ("completed", "done", None)
    assert body["started_at"] is not None and body["finished_at"] is not None
    summary = body["extraction_summary"]
    assert set(summary) == {"page_count", "pages", "warnings", "ocr"}
    assert summary["page_count"] == 2
    assert summary["ocr"] == {"engine": "tesseract", "version": "5.3.3.20231005"}
    assert set(summary["pages"][0]) == {
        "page_no",
        "text_source",
        "ocr_confidence",
        "line_count",
        "word_count",
        "rotation_corrected",
        "warnings",
        "duration_ms",
    }
    assert PRIVATE_KEYS.isdisjoint(body)


def test_m2_run_failed_shape_has_error_code_and_no_summary(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "crash")
    body = api_env.client.get(f"/runs/{queued.run_id}").json()
    assert (body["status"], body["error_code"], body["extraction_summary"]) == ("failed", "worker_crashed", None)
    assert body["current_stage"] == "text_extraction"
    assert body["finished_at"] is not None


def test_m2_run_events_are_a_flat_list_ordered_by_seq(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "valid")
    response = api_env.client.get(f"/runs/{queued.run_id}/events")
    assert response.status_code == 200
    events = response.json()
    assert isinstance(events, list) and len(events) == 1
    [event] = events
    assert set(event) == EVENT_KEYS
    assert (event["seq"], event["parent_seq"], event["event_type"], event["name"]) == (
        1,
        None,
        "stage",
        "text_extraction",
    )
    assert (event["outcome"], event["error_code"], event["attempt"], event["detail"]) == ("ok", None, 1, {})
    assert event["duration_ms"] >= 0
    assert (event["input_tokens"], event["output_tokens"]) == (None, None)


def test_m2_run_events_of_a_failed_run_carry_the_error_code(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "ocr_unavailable")
    [event] = api_env.client.get(f"/runs/{queued.run_id}/events").json()
    assert (event["outcome"], event["error_code"]) == ("error", "ocr_unavailable")


def test_m2_run_events_empty_list_for_a_run_with_no_events(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    assert api_env.client.get(f"/runs/{queued.run_id}/events").json() == []


@pytest.mark.parametrize("suffix", ["", "/events"])
@pytest.mark.parametrize("raw_id", [str(uuid.uuid4()), "not-a-uuid", "123", "00000000-0000-0000-0000-00000000000"])
def test_m2_unknown_or_malformed_run_id_is_404(api_env: ApiEnv, raw_id: str, suffix: str) -> None:
    response = api_env.client.get(f"/runs/{raw_id}{suffix}")
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}


def test_m2_documents_carry_run_id_and_current_stage(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    [item] = api_env.client.get("/documents").json()["items"]
    assert item["run_id"] == str(queued.run_id)
    assert (item["status"], item["current_stage"]) == ("queued", None)

    process(api_env, "valid")
    detail = api_env.client.get(f"/documents/{queued.document_id}").json()
    assert (detail["status"], detail["current_stage"], detail["run_id"]) == ("completed", "done", str(queued.run_id))
    assert PRIVATE_KEYS.isdisjoint(detail)


def test_m2_document_shows_the_failed_stage_and_code(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "hog_memory", extraction_memory_cap_mb=200)
    detail = api_env.client.get(f"/documents/{queued.document_id}").json()
    assert (detail["status"], detail["error_code"], detail["current_stage"]) == (
        "failed",
        "worker_memory_exceeded",
        "text_extraction",
    )


def test_m2_document_run_id_is_the_latest_run(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    with api_env.engine.begin() as connection:
        newest = connection.execute(
            text(
                "INSERT INTO processing_runs (document_id, status, config_snapshot, created_at) "
                "VALUES (:d, 'queued', '{}', now() + interval '1 minute') RETURNING id"
            ),
            {"d": queued.document_id},
        ).scalar_one()
    assert api_env.client.get(f"/documents/{queued.document_id}").json()["run_id"] == str(newest)


def test_m2_upload_response_has_run_id_and_stage(api_env: ApiEnv) -> None:
    """POST /documents (real intake) returns the new run's id; the run is queued and has no stage yet."""
    body = post_file(api_env.client, documents.pdf_bytes(1)).json()
    assert uuid.UUID(body["run_id"])
    assert (body["status"], body["current_stage"]) == ("queued", None)
    run = api_env.client.get(f"/runs/{body['run_id']}").json()
    assert run["document_id"] == body["id"]
    assert run["status"] == "queued"

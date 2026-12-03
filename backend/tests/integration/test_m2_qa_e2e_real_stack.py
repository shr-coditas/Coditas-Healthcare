"""M2 end to end through the REAL stack (QA): upload -> intake -> queued run -> REAL supervisor thread (lifespan) ->
REAL isolated worker -> real Tesseract -> API, on `healthcare_test` with a temporary storage directory.

Four synthetic documents are uploaded over HTTP; the test polls the document and run endpoints until each run is
terminal, then checks the summary fields, the `text_extraction` event and that no response carries document text.
"""

import json
import time
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.pipeline.supervisor import Supervisor
from tests.support import extraction_docs as docs
from tests.support import qa_docs as qa
from tests.support.api_env import ApiEnv, post_file, response_text
from tests.support.extraction_docs import needs_tesseract
from tests.support.qa_env import real_settings
from tests.support.supervisor_env import assert_trace_invariants, factory_for

pytestmark = [pytest.mark.db, pytest.mark.ocr, needs_tesseract]

TERMINAL = {"completed", "failed"}
WAIT_S = 100.0
SUMMARY_PAGE_KEYS = {
    "page_no",
    "text_source",
    "ocr_confidence",
    "line_count",
    "word_count",
    "rotation_corrected",
    "warnings",
    "duration_ms",
}


@dataclass
class Uploaded:
    name: str
    document_id: str
    run_id: str
    body: dict[str, Any]


def documents_to_upload() -> dict[str, tuple[bytes, str, str]]:
    """name -> (bytes, filename, content type): the four scenarios kept after the scope trim."""
    return {
        "text_pdf": (docs.source_pdf("tabular").read_bytes(), "text.pdf", "application/pdf"),
        "scanned_pdf": (qa.scanned_report_pdf(2, 200), "scan.pdf", "application/pdf"),
        "blank_page": (docs.blank_pdf(1), "blank.pdf", "application/pdf"),
        "text_15_pages": (qa.dense_text_pdf(15), "fifteen.pdf", "application/pdf"),
    }


def start_stack(env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the lifespan start the REAL supervisor (real worker, real Tesseract) on the test database."""
    settings = real_settings(env)
    app.dependency_overrides[get_settings] = lambda: settings

    def start(given: Any) -> Supervisor:
        supervisor = Supervisor(given, factory_for(env))
        supervisor.start()
        return supervisor

    monkeypatch.setattr("app.main.start_supervisor", start)


def wait_terminal(client: TestClient, run_id: str) -> dict[str, Any]:
    """Poll GET /runs/{id} until the run is completed or failed (fails the test after WAIT_S seconds)."""
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in TERMINAL:
            return body
        time.sleep(0.25)
    pytest.fail(f"run {run_id} still not terminal after {WAIT_S} s")


def test_m2_qa_e2e_four_documents_through_the_real_stack(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    start_stack(api_env, monkeypatch)
    uploads: dict[str, Uploaded] = {}
    runs: dict[str, dict[str, Any]] = {}
    transcript: list[str] = []
    with TestClient(app) as client:
        for name, (data, filename, content_type) in documents_to_upload().items():
            response = post_file(client, data, filename, content_type)
            assert response.status_code == 202, f"{name}: {response.text}"
            body = response.json()
            assert body["run_id"] is not None
            uploads[name] = Uploaded(name, body["id"], body["run_id"], body)
            transcript.append(response_text(response))
        for name, upload in uploads.items():
            runs[name] = wait_terminal(client, upload.run_id)
            document = client.get(f"/documents/{upload.document_id}")
            assert document.status_code == 200
            assert (document.json()["status"], document.json()["current_stage"]) == ("completed", "done"), name
            events = client.get(f"/runs/{upload.run_id}/events")
            assert events.status_code == 200
            [event] = events.json()
            assert (event["event_type"], event["name"], event["outcome"], event["seq"]) == (
                "stage",
                "text_extraction",
                "ok",
                1,
            ), name
            assert event["duration_ms"] > 0 and event["error_code"] is None
            assert_trace_invariants([{**event, "event_type": event["event_type"]}])
            transcript += [response_text(document), response_text(events), json.dumps(runs[name])]
        transcript.append(response_text(client.get("/documents")))
        listing = client.get("/documents").json()["items"]
        assert len(listing) == 4

    for name, run in runs.items():
        assert (run["status"], run["error_code"], run["current_stage"]) == ("completed", None, "done"), name
        assert run["started_at"] and run["finished_at"]
        summary = run["extraction_summary"]
        assert set(summary) == {"page_count", "pages", "warnings", "ocr"}, name
        assert all(set(page) == SUMMARY_PAGE_KEYS for page in summary["pages"]), name

    # (i) text PDF: pdf_text, no confidence, no OCR
    text = runs["text_pdf"]["extraction_summary"]
    assert text["page_count"] == 1 and text["ocr"] is None and text["warnings"] == []
    assert [(p["text_source"], p["ocr_confidence"]) for p in text["pages"]] == [("pdf_text", None)]
    assert text["pages"][0]["line_count"] > 10

    # (ii) scanned PDF: every page OCRed with a confidence, flagged as a fallback
    scanned = runs["scanned_pdf"]["extraction_summary"]
    assert scanned["page_count"] == 2 and scanned["ocr"]["engine"] == "tesseract"
    assert [p["text_source"] for p in scanned["pages"]] == ["ocr", "ocr"]
    assert all(60 <= p["ocr_confidence"] <= 100 and p["line_count"] > 10 for p in scanned["pages"])
    assert scanned["warnings"] == ["ocr_fallback"]

    # (v) blank page: flagged, no OCR engine needed, no text found
    blank = runs["blank_page"]["extraction_summary"]
    assert blank["ocr"] is None and blank["pages"][0]["line_count"] == 0
    assert blank["warnings"] == ["blank_page", "ocr_fallback", "no_text_found"]

    # (vi) 15 text pages: all read from the text layer
    long = runs["text_15_pages"]["extraction_summary"]
    assert long["page_count"] == 15 and long["ocr"] is None
    assert [p["page_no"] for p in long["pages"]] == list(range(1, 16))
    assert {p["text_source"] for p in long["pages"]} == {"pdf_text"}

    # nothing with document text in any response seen above (the planted identifiers of the synthetic reports too)
    everything = "\n".join(transcript)
    words = ["Hemoglobin", "Glucose", "Platelet", *docs.phi_values("tabular"), *docs.phi_values("ticket")]
    for word in words:
        assert word not in everything, f"document text leaked into an API response: {word[:3]}..."

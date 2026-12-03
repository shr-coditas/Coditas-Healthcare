"""M2-AC7 (supervisor side): no raw text reaches the DB, the logs or any API response.

Two ways text could get in: the document itself (the canary is printed on its page) and a worker that tries to pass
text through its answer. The real worker is covered by the QA agent with the same `assert_no_canaries_in_db` helper.
"""

import logging

import pymupdf
import pytest

from tests.support.api_env import (
    ApiEnv,
    assert_no_canaries,
    assert_no_canaries_in_db,
    database_text_dump,
    log_text,
    queue_run,
    response_text,
)
from tests.support.supervisor_env import process

pytestmark = pytest.mark.db

PRINTED_CANARIES = ["CANARY-Jane-Q-Doe", "MRN-CANARY-4471920"]
SMUGGLED = ["CANARY-SMUGGLED-TEXT", "CANARY free text"]


def pdf_printing(*lines: str) -> bytes:
    """A real text PDF with the given synthetic lines on its page."""
    doc = pymupdf.open()
    page = doc.new_page()
    for index, line in enumerate(lines):
        page.insert_text((72, 72 + 20 * index), line)
    return doc.tobytes()


def test_m2_ac7_dump_helper_really_sees_every_table(api_env: ApiEnv) -> None:
    """The scan must see a planted value in the tables a run touches (a scan that sees nothing proves nothing)."""
    queued = queue_run(api_env)
    process(api_env, "valid")
    dump = database_text_dump(api_env.engine)
    for table in ("documents", "processing_runs", "audit_log", "agent_events"):
        assert f"{table}: " in dump
    assert str(queued.run_id) in dump
    with pytest.raises(AssertionError, match="processing_runs"):
        assert_no_canaries_in_db(api_env.engine, [str(queued.run_id)])


@pytest.mark.parametrize(
    "target",
    ["valid", "valid_ocr", "with_text_field", "with_text_in_page", "with_text_in_warning", "with_text_in_ocr_version"],
)
def test_m2_ac7_no_canary_in_db_logs_or_responses(
    api_env: ApiEnv, caplog: pytest.LogCaptureFixture, target: str
) -> None:
    queued = queue_run(api_env, data=pdf_printing(*PRINTED_CANARIES))
    with caplog.at_level(logging.DEBUG):
        process(api_env, target)

    canaries = PRINTED_CANARIES + SMUGGLED
    assert_no_canaries_in_db(api_env.engine, canaries)
    responses = [
        api_env.client.get(f"/runs/{queued.run_id}"),
        api_env.client.get(f"/runs/{queued.run_id}/events"),
        api_env.client.get("/documents"),
        api_env.client.get(f"/documents/{queued.document_id}"),
    ]
    assert_no_canaries(
        canaries,
        logs=log_text(caplog.records),
        responses="\n".join(response_text(response) for response in responses),
    )


def test_m2_ac7_extraction_summary_holds_only_the_documented_metadata_keys(api_env: ApiEnv) -> None:
    queued = queue_run(api_env, data=pdf_printing(*PRINTED_CANARIES))
    process(api_env, "valid_ocr")
    run = api_env.client.get(f"/runs/{queued.run_id}").json()
    summary = run["extraction_summary"]
    assert set(summary) == {"page_count", "pages", "warnings", "ocr"}
    for page in summary["pages"]:
        assert set(page) == {
            "page_no",
            "text_source",
            "ocr_confidence",
            "line_count",
            "word_count",
            "rotation_corrected",
            "warnings",
            "duration_ms",
        }

"""M2-AC11 with the REAL supervisor and worker (QA): an unusable Tesseract fails only the runs that need OCR.

With a wrong `tesseract_cmd` a scanned PDF, a PNG and a mixed PDF end `failed(ocr_unavailable)`, a text-only PDF still
completes; with the real Tesseract the version lands in `config_snapshot.versions.tesseract` AND in
`extraction_summary.ocr.version`. The bad-path tests need no Tesseract install; the good-path tests do.
"""

import pytest

from app.worker.ocr import check_ocr_available
from tests.support import extraction_docs as docs
from tests.support import qa_docs as qa
from tests.support.api_env import ApiEnv
from tests.support.qa_env import process_real, queue_typed, real_settings
from tests.support.supervisor_env import event_rows, run_row

pytestmark = pytest.mark.db


def run_with(env: ApiEnv, data: bytes, file_type: str, tesseract_cmd: str) -> dict[str, object]:
    queued = queue_typed(env, data, file_type)
    assert process_real(env, real_settings(env, tesseract_cmd=tesseract_cmd)) is True
    return run_row(env, queued.run_id)


# ---------------------------------------------------------------- Tesseract unusable (no install needed)


@pytest.mark.parametrize(
    ("label", "build", "file_type"),
    [
        pytest.param("scanned_pdf", lambda: qa.scanned_report_pdf(1, 150), "pdf", id="scanned_pdf"),
        pytest.param("png", lambda: docs.png_bytes(docs.render_source("ticket", 150)), "png", id="png"),
        pytest.param(
            "mixed_pdf", lambda: docs.mixed_pdf(("tabular",), ("two_column",), dpi=100), "pdf", id="mixed_pdf"
        ),
    ],
)
def test_m2_qa_ac11_bad_tesseract_path_fails_a_document_that_needs_ocr(
    api_env: ApiEnv, label: str, build: object, file_type: str
) -> None:
    run = run_with(api_env, build(), file_type, docs.WRONG_TESSERACT)  # type: ignore[operator]
    assert (run["status"], run["error_code"]) == ("failed", "ocr_unavailable"), label
    assert run["extraction_summary"] is None
    assert "versions" not in run["config_snapshot"]  # type: ignore[operator]
    [event] = event_rows(api_env, run["id"])  # type: ignore[arg-type]
    assert (event["outcome"], event["error_code"]) == ("error", "ocr_unavailable")
    assert docs.WRONG_TESSERACT not in str(run["config_snapshot"]), "the configured path is not copied anywhere"


def test_m2_qa_ac11_bad_tesseract_path_still_completes_a_text_only_pdf(api_env: ApiEnv) -> None:
    run = run_with(api_env, docs.source_pdf("tabular").read_bytes(), "pdf", docs.WRONG_TESSERACT)
    assert (run["status"], run["error_code"]) == ("completed", None)
    summary = run["extraction_summary"]
    assert summary["ocr"] is None and [p["text_source"] for p in summary["pages"]] == ["pdf_text"]  # type: ignore[index]
    assert run["config_snapshot"]["versions"] == {"tesseract": None}  # type: ignore[index]  # no OCR, so no version


def test_m2_qa_ac11_a_blank_scan_needs_no_tesseract(api_env: ApiEnv) -> None:
    """A page with no ink is flagged blank without starting Tesseract, so an unusable install does not matter."""
    run = run_with(api_env, docs.blank_pdf(1), "pdf", docs.WRONG_TESSERACT)
    assert (run["status"], run["error_code"]) == ("completed", None)
    assert run["extraction_summary"]["warnings"] == ["blank_page", "ocr_fallback", "no_text_found"]  # type: ignore[index]


# ---------------------------------------------------------------- Tesseract available


@docs.needs_tesseract
@pytest.mark.ocr
def test_m2_qa_ac11_the_tesseract_version_is_recorded_in_the_snapshot_and_the_summary(api_env: ApiEnv) -> None:
    assert docs.TESSERACT is not None
    installed = check_ocr_available(docs.TESSERACT)
    run = run_with(api_env, qa.scanned_report_pdf(1, 150), "pdf", docs.TESSERACT)
    assert (run["status"], run["error_code"]) == ("completed", None)
    assert run["config_snapshot"]["versions"] == {"tesseract": installed}  # type: ignore[index]
    assert run["extraction_summary"]["ocr"] == {"engine": "tesseract", "version": installed}  # type: ignore[index]
    assert installed.startswith("5.")
    assert docs.TESSERACT not in str(run["config_snapshot"])


@docs.needs_tesseract
@pytest.mark.ocr
def test_m2_qa_ac11_a_text_only_pdf_with_the_real_tesseract_records_no_version(api_env: ApiEnv) -> None:
    """Tesseract is checked when a page needs it, not at startup: a text PDF never touches it."""
    assert docs.TESSERACT is not None
    run = run_with(api_env, docs.source_pdf("two_column").read_bytes(), "pdf", docs.TESSERACT)
    assert run["status"] == "completed" and run["extraction_summary"]["ocr"] is None  # type: ignore[index]
    assert run["config_snapshot"]["versions"] == {"tesseract": None}  # type: ignore[index]

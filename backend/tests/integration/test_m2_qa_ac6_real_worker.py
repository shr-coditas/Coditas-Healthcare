"""M2-AC6 with the REAL supervisor, REAL worker and REAL Tesseract (QA): timeouts end the run and leave no process.

Each test processes a synthetic scanned PDF with deliberately tight limits, then compares the test's own child-process
list before and after (psutil, only descendants of this test process), so no `tesseract.exe` and no worker python may
remain. Marked `db` and `ocr`: skipped with a clear reason when Postgres or Tesseract is missing.
"""

import time

import pytest

from app.core.config import Settings
from tests.support import extraction_docs as docs
from tests.support import qa_docs as qa
from tests.support.api_env import ApiEnv, queue_run
from tests.support.extraction_docs import needs_tesseract
from tests.support.qa_env import process_real, queue_typed, real_settings
from tests.support.supervisor_env import assert_trace_invariants, event_rows, run_row

pytestmark = [pytest.mark.db, pytest.mark.ocr, needs_tesseract]

DEADLINE_MARGIN_S = 2.0  # M2-AC6: terminated within deadline + 2 s


def test_m2_qa_ac6_default_page_timeout_is_shorter_than_the_document_deadline() -> None:
    """The page timeout can only fire first on a slow page if its default is the smaller number."""
    defaults = {name: field.default for name, field in Settings.model_fields.items()}
    assert defaults["ocr_page_timeout_s"] < defaults["extraction_deadline_s"]


def run_and_measure(env: ApiEnv, data: bytes, **overrides: object) -> tuple[dict[str, object], float, dict[int, str]]:
    """Process one scanned document with the real worker: (run row, elapsed seconds, leftover child processes)."""
    queued = queue_run(env, data=data)
    before = qa.our_children()
    started = time.monotonic()
    assert process_real(env, real_settings(env, **overrides)) is True
    elapsed = time.monotonic() - started
    return run_row(env, queued.run_id), elapsed, qa.leftover_children(before)


def test_m2_qa_ac6_a_slow_ocr_page_fails_the_run_before_the_document_deadline_and_leaves_no_process(
    api_env: ApiEnv,
) -> None:
    """ocr_page_timeout_s=1 on a real 300 dpi scan (orientation detection alone takes 1.5-4 s) with a 30 s deadline."""
    data = qa.scanned_report_pdf(1, 300)
    run, elapsed, leftovers = run_and_measure(api_env, data, ocr_page_timeout_s=1.0, extraction_deadline_s=30.0)

    assert (run["status"], run["error_code"]) == ("failed", "extraction_failed"), "the documented page-timeout code"
    assert elapsed < 15.0, "the page timeout ended the run long before the 30 s document deadline"
    assert leftovers == {}, f"processes left behind: {leftovers}"
    [event] = event_rows(api_env, run["id"])  # type: ignore[arg-type]
    assert (event["name"], event["outcome"], event["error_code"]) == ("text_extraction", "error", "extraction_failed")
    assert_trace_invariants([event])


def test_m2_qa_ac6_the_document_deadline_kills_the_worker_and_its_tesseract_child(api_env: ApiEnv) -> None:
    """8 scanned pages need about 14 s; a 4 s deadline must end the run by kill, mid-OCR, within deadline + 2 s."""
    deadline = 4.0
    data = qa.scanned_report_pdf(8, 150)
    run, elapsed, leftovers = run_and_measure(api_env, data, extraction_deadline_s=deadline)

    assert (run["status"], run["error_code"]) == ("failed", "extraction_timeout")
    assert deadline <= elapsed < deadline + DEADLINE_MARGIN_S, f"took {elapsed:.2f} s for a {deadline} s deadline"
    assert leftovers == {}, f"processes left behind: {leftovers}"
    [event] = event_rows(api_env, run["id"])  # type: ignore[arg-type]
    assert (event["outcome"], event["error_code"]) == ("error", "extraction_timeout")


def test_m2_qa_ac6_a_run_that_fits_the_deadline_leaves_no_process_either(api_env: ApiEnv) -> None:
    """Control: the normal path (no kill) must not leak a Tesseract child or the worker either."""
    run, _, leftovers = run_and_measure(api_env, qa.scanned_report_pdf(1, 150))
    assert (run["status"], run["error_code"]) == ("completed", None)
    assert leftovers == {}, f"processes left behind: {leftovers}"


def test_m2_qa_ac6_a_large_real_page_under_a_low_memory_cap_is_worker_memory_exceeded(api_env: ApiEnv) -> None:
    """A 23-megapixel scan (inside the 25 MP intake limit, about 70 MB as RGB, several copies while loading) against a
    200 MB job cap: the worker cannot hold it. Measured: the same file peaks at about 420 MB under the 1 GB default."""
    data = docs.png_bytes(docs.render_source("tabular", 500))
    queued = queue_typed(api_env, data, "png")
    before = qa.our_children()
    assert process_real(api_env, real_settings(api_env, extraction_memory_cap_mb=200)) is True
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"]) == ("failed", "worker_memory_exceeded")
    assert qa.leftover_children(before) == {}

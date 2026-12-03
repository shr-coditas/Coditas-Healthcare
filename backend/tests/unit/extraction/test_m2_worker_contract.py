"""The worker contract of specs/06 "M2 detailed design": result shape, NO text, closed code sets, typed failures.

The supervisor validates the answer with a strict Pydantic model; these tests pin exactly what it may receive.
"""

import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from app.worker import extract
from app.worker.extract import DOCUMENT_WARNINGS, FAILURE_CODES, PAGE_WARNINGS, extract_document
from tests.support import extraction_docs as docs
from tests.support.extraction_docs import StubTesseract

PAGE_KEYS = {
    "page_no",
    "text_source",
    "ocr_confidence",
    "line_count",
    "word_count",
    "rotation_corrected",
    "warnings",
    "duration_ms",
}
RESULT_KEYS = {"ok", "page_count", "pages", "warnings", "ocr"}
ALLOWED_STRINGS = {"pdf_text", "ocr", "tesseract", "5.4.0", *DOCUMENT_WARNINGS}
CANARY = "CANARY-Jane-Doe-0012345"


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> StubTesseract:
    stub = docs.install_stub_tesseract(monkeypatch)
    stub.rows = [(CANARY, 91.0, 0), ("Hemoglobin", 88.0, 1)]  # text the engine "read": it must not come back out
    return stub


def strings_in(node: Any) -> list[str]:
    """Every string anywhere in the result (keys excluded)."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in strings_in(value)]
    if isinstance(node, list):
        return [s for value in node for s in strings_in(value)]
    return []


def text_pdf_with_canary(tmp_path: Path) -> str:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), f"Patient name {CANARY} Hemoglobin 13.2 g/dL reference range 12.0-15.5")
    return docs.write(tmp_path, "canary.pdf", doc.tobytes())


def test_success_shape_for_a_text_pdf(tmp_path: Path) -> None:
    result = extract_document(text_pdf_with_canary(tmp_path), "pdf", docs.make_limits(docs.WRONG_TESSERACT))
    assert set(result) == RESULT_KEYS
    assert result["ok"] is True and result["page_count"] == 1 and result["ocr"] is None
    (page,) = result["pages"]
    assert set(page) == PAGE_KEYS
    assert page["text_source"] == "pdf_text" and page["line_count"] == 1 and page["word_count"] == 9
    assert isinstance(page["duration_ms"], int) and page["duration_ms"] >= 0


def test_success_shape_for_an_ocr_page(tmp_path: Path, stub: StubTesseract) -> None:
    path = docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100)))
    result = extract_document(path, "png", docs.make_limits("stub"))
    assert set(result) == RESULT_KEYS
    assert set(result["pages"][0]) == PAGE_KEYS
    assert result["ocr"] == {"engine": "tesseract", "version": "5.4.0"}
    assert result["pages"][0]["ocr_confidence"] == pytest.approx(89.5)


def test_the_result_contains_no_text_from_the_document(tmp_path: Path, stub: StubTesseract) -> None:
    """Neither the text layer nor what the OCR engine read may appear anywhere in the returned dict."""
    for path, file_type in (
        (text_pdf_with_canary(tmp_path), "pdf"),
        (docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100))), "png"),
        (docs.write(tmp_path, "scan.pdf", docs.scanned_pdf("tabular", 100)), "pdf"),
    ):
        result = extract_document(path, file_type, docs.make_limits("stub"))
        assert result["ok"] is True
        assert CANARY not in json.dumps(result) and "Hemoglobin" not in json.dumps(result)
        assert set(strings_in(result)) <= ALLOWED_STRINGS  # only vocabulary words, codes and the engine version


def test_the_result_is_json_serialisable_and_small(tmp_path: Path, stub: StubTesseract) -> None:
    pages = 15
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page().insert_text((72, 72), "Synthetic page with more than thirty characters of text")
    result = extract_document(docs.write(tmp_path, "fifteen.pdf", doc.tobytes()), "pdf", docs.make_limits("stub"))
    assert result["page_count"] == pages == len(result["pages"])
    assert len(json.dumps(result)) < 8_000  # far below the 1 MB pipe cap


def test_warning_codes_are_from_the_closed_sets(tmp_path: Path, stub: StubTesseract) -> None:
    blank = docs.write(tmp_path, "b.pdf", docs.blank_pdf())
    result = extract_document(blank, "pdf", docs.make_limits("stub"))
    assert set(result["pages"][0]["warnings"]) <= set(PAGE_WARNINGS)
    assert set(result["warnings"]) <= set(DOCUMENT_WARNINGS)
    assert "no_text_found" in DOCUMENT_WARNINGS and "no_text_found" not in PAGE_WARNINGS
    assert set(PAGE_WARNINGS) == {
        "blank_page",
        "low_resolution",
        "rotation_corrected",
        "rotation_uncertain",
        "ocr_fallback",
    }


@pytest.mark.parametrize("file_type", ["docx", "", "PDF", "gif"])
def test_unsupported_file_type_is_extraction_failed(tmp_path: Path, file_type: str) -> None:
    path = docs.write(tmp_path, "x.pdf", docs.blank_pdf())
    assert extract_document(path, file_type, docs.make_limits()) == {"ok": False, "code": "extraction_failed"}


@pytest.mark.parametrize("file_type", ["pdf", "png"])
def test_garbage_input_is_extraction_failed_without_a_message(tmp_path: Path, file_type: str) -> None:
    path = docs.write(tmp_path, "garbage.bin", b"not a document " + CANARY.encode())
    result = extract_document(path, file_type, docs.make_limits())
    assert result == {"ok": False, "code": "extraction_failed"}
    assert CANARY not in json.dumps(result)


def test_missing_file_is_extraction_failed(tmp_path: Path) -> None:
    result = extract_document(str(tmp_path / "gone.pdf"), "pdf", docs.make_limits())
    assert result == {"ok": False, "code": "extraction_failed"}


@pytest.mark.parametrize(
    "limits",
    [
        {},
        {"render_dpi": 300},
        {**docs.make_limits(), "render_dpi": 0},
        {**docs.make_limits(), "ocr_page_timeout_s": -1},
    ],
)
def test_invalid_limits_are_extraction_failed(tmp_path: Path, limits: dict[str, Any]) -> None:
    path = docs.write(tmp_path, "x.pdf", docs.blank_pdf())
    assert extract_document(path, "pdf", limits) == {"ok": False, "code": "extraction_failed"}


def test_an_unexpected_error_inside_a_page_is_extraction_failed_without_its_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise ValueError(f"boom {CANARY}")

    monkeypatch.setattr(extract, "reconstruct_lines", explode)
    path = docs.write(tmp_path, "x.pdf", docs.source_pdf("tabular").read_bytes())
    result = extract_document(path, "pdf", docs.make_limits())
    assert result == {"ok": False, "code": "extraction_failed"}
    assert CANARY not in caplog.text and "ValueError" in caplog.text  # the error TYPE is logged, never the message


def test_an_ocr_page_timeout_fails_the_whole_document_as_extraction_failed(tmp_path: Path, stub: StubTesseract) -> None:
    """Documented choice: no partial result with a silently missing page."""
    stub.data_error = RuntimeError("Tesseract process timeout")
    path = docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100)))
    assert extract_document(path, "png", docs.make_limits("stub")) == {"ok": False, "code": "extraction_failed"}


def test_memory_error_is_not_swallowed_so_the_isolation_layer_can_report_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def exhaust(*args: object, **kwargs: object) -> None:
        raise MemoryError

    monkeypatch.setattr(extract, "build_result", exhaust)
    with pytest.raises(MemoryError):
        extract_document("ignored", "pdf", docs.make_limits())


def test_failure_codes_are_the_two_agreed_ones() -> None:
    assert FAILURE_CODES == ("ocr_unavailable", "extraction_failed")


def test_the_worker_module_does_not_read_application_settings_or_import_db_http() -> None:
    import subprocess
    import sys

    code = (
        "import sys, app.worker.extract;"
        "names = ('sqlalchemy', 'psycopg', 'httpx', 'requests', 'urllib3', 'groq', 'fastapi', 'pydantic_settings',"
        " 'app.core.config', 'app.db');"
        "print(','.join(m for m in names if m in sys.modules))"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == ""

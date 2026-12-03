"""M2-AC4: a mixed document (some pages text, some scanned) is handled per page.

Uses the stub engine, so it runs without Tesseract; the real-engine version is in tests/integration.
"""

from pathlib import Path

import pymupdf
import pytest

from app.worker.extract import Limits, extract_document, extract_pages
from tests.support import extraction_docs as docs
from tests.support.extraction_docs import StubTesseract


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> StubTesseract:
    return docs.install_stub_tesseract(monkeypatch)


def ocr_calls(stub: StubTesseract) -> int:
    return sum(1 for kind, _ in stub.calls if kind == "data")


def test_m2_ac4_each_page_uses_its_own_method(tmp_path: Path, stub: StubTesseract) -> None:
    path = docs.write(tmp_path, "mixed.pdf", docs.mixed_pdf(("tabular", "ticket"), ("two_column",)))
    result = extract_document(path, "pdf", docs.make_limits("stub"))
    assert result["ok"] is True and result["page_count"] == 3
    assert [(p["page_no"], p["text_source"]) for p in result["pages"]] == [(1, "pdf_text"), (2, "pdf_text"), (3, "ocr")]
    assert [p["ocr_confidence"] for p in result["pages"]] == [None, None, 80.0]
    assert [p["warnings"] for p in result["pages"]] == [[], [], ["ocr_fallback"]]
    assert result["ocr"] == {"engine": "tesseract", "version": "5.4.0"}
    assert result["warnings"] == ["ocr_fallback"]
    assert ocr_calls(stub) == 1  # OCR ran for the scanned page only


def test_m2_ac4_scanned_page_in_the_middle_keeps_page_order(tmp_path: Path, stub: StubTesseract) -> None:
    doc = pymupdf.open()
    for part in (docs.mixed_pdf(("tabular",), ()), docs.scanned_pdf("ticket", 150), docs.mixed_pdf(("ticket",), ())):
        with pymupdf.open("pdf", part) as piece:
            doc.insert_pdf(piece)
    path = docs.write(tmp_path, "middle.pdf", doc.tobytes())
    pages, _ = extract_pages(path, "pdf", Limits.from_dict(docs.make_limits("stub")))
    assert [(p.page_no, p.text_source) for p in pages] == [(1, "pdf_text"), (2, "ocr"), (3, "pdf_text")]


def test_m2_ac4_a_page_with_a_sparse_text_layer_falls_back_to_ocr(tmp_path: Path, stub: StubTesseract) -> None:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Page 1")  # 5 characters: below the default 30
    path = docs.write(tmp_path, "sparse.pdf", doc.tobytes())
    (page,) = extract_document(path, "pdf", docs.make_limits("stub"))["pages"]
    assert page["text_source"] == "ocr" and "ocr_fallback" in page["warnings"]


def test_m2_ac4_the_sparse_threshold_comes_from_the_limits(tmp_path: Path, stub: StubTesseract) -> None:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Page 1")
    path = docs.write(tmp_path, "sparse.pdf", doc.tobytes())
    (page,) = extract_document(path, "pdf", docs.make_limits("stub", sparse_text_min_chars=5))["pages"]
    assert page["text_source"] == "pdf_text" and page["warnings"] == []
    assert stub.calls == []


@pytest.mark.parametrize("file_type", ["png", "jpeg"])
def test_m2_ac4_an_image_file_is_always_ocr(tmp_path: Path, stub: StubTesseract, file_type: str) -> None:
    image = docs.render_source("tabular", 150)
    data = docs.png_bytes(image) if file_type == "png" else docs.jpeg_bytes(image)
    result = extract_document(docs.write(tmp_path, "scan.bin", data), file_type, docs.make_limits("stub"))
    assert result["page_count"] == 1
    assert result["pages"][0]["text_source"] == "ocr"
    assert result["pages"][0]["warnings"] == []  # an image is not a "fallback"

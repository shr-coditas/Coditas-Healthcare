"""M2-AC11: Tesseract is checked, not assumed. A missing or unusable install fails with the typed `ocr_unavailable`.

Uses the REAL pytesseract against a path that does not exist (no Tesseract install needed), or a stub for missing data.
"""

from pathlib import Path

import pytest

from app.worker.extract import extract_document
from tests.support import extraction_docs as docs
from tests.support.extraction_docs import StubTesseract

UNAVAILABLE = {"ok": False, "code": "ocr_unavailable"}


@pytest.mark.parametrize("file_type", ["png", "jpeg"])
def test_m2_ac11_wrong_tesseract_path_fails_an_image_with_ocr_unavailable(tmp_path: Path, file_type: str) -> None:
    image = docs.render_source("tabular", 100)
    data = docs.png_bytes(image) if file_type == "png" else docs.jpeg_bytes(image)
    path = docs.write(tmp_path, "scan.bin", data)
    assert extract_document(path, file_type, docs.make_limits(docs.WRONG_TESSERACT)) == UNAVAILABLE


def test_m2_ac11_scanned_pdf_fails_with_ocr_unavailable(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "scan.pdf", docs.scanned_pdf("tabular", 100))
    assert extract_document(path, "pdf", docs.make_limits(docs.WRONG_TESSERACT)) == UNAVAILABLE


def test_m2_ac11_a_text_only_pdf_still_succeeds_without_tesseract(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "text.pdf", docs.source_pdf("tabular").read_bytes())
    result = extract_document(path, "pdf", docs.make_limits(docs.WRONG_TESSERACT))
    assert result["ok"] is True and result["ocr"] is None
    assert result["pages"][0]["text_source"] == "pdf_text"


def test_m2_ac11_a_mixed_pdf_fails_because_one_page_needs_ocr(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "mixed.pdf", docs.mixed_pdf(("tabular",), ("ticket",), dpi=100))
    assert extract_document(path, "pdf", docs.make_limits(docs.WRONG_TESSERACT)) == UNAVAILABLE


def test_m2_ac11_missing_eng_data_is_ocr_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub = docs.install_stub_tesseract(monkeypatch)
    stub.languages = ["osd"]
    path = docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100)))
    assert extract_document(path, "png", docs.make_limits("stub")) == UNAVAILABLE
    assert stub.calls == []  # nothing was run once the check failed


def test_m2_ac11_the_installed_version_is_returned_for_config_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub: StubTesseract = docs.install_stub_tesseract(monkeypatch)
    stub.version = "5.4.0.20240606"
    path = docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100)))
    result = extract_document(path, "png", docs.make_limits("stub"))
    assert result["ocr"] == {"engine": "tesseract", "version": "5.4.0.20240606"}


def test_m2_ac11_the_check_runs_once_per_document_not_per_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stub = docs.install_stub_tesseract(monkeypatch)
    versions: list[int] = []
    original = stub.get_tesseract_version
    monkeypatch.setattr(stub, "get_tesseract_version", lambda: (versions.append(1), original())[1])
    data = docs.image_only_pdf([docs.render_source("tabular", 100)] * 3, 100)
    result = extract_document(docs.write(tmp_path, "three.pdf", data), "pdf", docs.make_limits("stub"))
    assert result["page_count"] == 3 and len(versions) == 1

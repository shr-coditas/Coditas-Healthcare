"""M2-AC1: a text-layer PDF gives text + lines with page numbers, extraction method `pdf_text`.

The text-level checks call the extraction functions directly on synthetic documents (the worker's own answer never
carries text). No Tesseract is needed: a text PDF must never reach OCR.
"""

from pathlib import Path

import pymupdf
import pytest

from app.worker.extract import Limits, extract_pages
from app.worker.pages import extract_text_layer
from tests.support import extraction_docs as docs

LIMITS = Limits.from_dict(docs.make_limits(docs.WRONG_TESSERACT))  # an unusable Tesseract proves OCR is never used


@pytest.mark.parametrize("layout", docs.LAYOUTS)
def test_m2_ac1_text_pdf_is_read_from_the_text_layer(layout: str) -> None:
    pages, version = extract_pages(str(docs.source_pdf(layout)), "pdf", LIMITS)
    assert version is None  # Tesseract was never consulted
    assert [(page.page_no, page.text_source) for page in pages] == [(1, "pdf_text")]
    page = pages[0]
    assert page.ocr_confidence is None
    assert page.rotation_corrected == 0 and page.warnings == []
    assert len(page.lines) > 10
    assert page.lines[0].text.endswith("Diagnostics (Synthetic)")


@pytest.mark.parametrize("layout", docs.LAYOUTS)
def test_m2_ac1_text_layer_words_carry_boxes_inside_the_page(layout: str) -> None:
    with pymupdf.open(docs.source_pdf(layout)) as doc:
        page = doc[0]
        words = extract_text_layer(page)
        assert words and all(word.text.strip() for word in words)
        for word in words:
            assert 0 <= word.left < word.right <= page.rect.width + 1
            assert 0 <= word.top < word.bottom <= page.rect.height + 1


def test_m2_ac1_page_numbers_follow_document_order(tmp_path: Path) -> None:
    doc = pymupdf.open()
    for number in (1, 2, 3):
        doc.new_page().insert_text((72, 72), f"Synthetic report page number {number} with enough characters")
    path = docs.write(tmp_path, "three.pdf", doc.tobytes())
    pages, _ = extract_pages(path, "pdf", LIMITS)
    assert [page.page_no for page in pages] == [1, 2, 3]
    assert [page.text_source for page in pages] == ["pdf_text"] * 3
    for number, page in enumerate(pages, start=1):
        assert f"number {number}" in page.lines[0].text


def test_m2_ac1_a_text_layer_page_with_no_words_is_empty_not_an_error() -> None:
    with pymupdf.open() as doc:
        assert extract_text_layer(doc.new_page()) == []

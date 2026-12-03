"""M2-AC2 with REAL Tesseract: scanned PDF and JPG/PNG take the `ocr` method with a per-page mean confidence.

Marked `ocr`; skipped with a clear reason when no Tesseract is found (TESSERACT_CMD, PATH or the default per-user
location). Synthetic documents only. The "isolated" tests run the real worker path (`run_isolated`: spawned process,
Job Object, one Tesseract child).
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from app.isolation import run_isolated
from app.worker.extract import Limits, extract_pages
from tests.support import extraction_docs as docs

pytestmark = [pytest.mark.ocr, docs.needs_tesseract]
TARGET = "app.worker.extract:extract_document"
LAYOUT_ANCHORS = ("Hemoglobin", "Platelet Count", "Glucose", "Sodium")


def read(path: str, file_type: str) -> Any:
    return extract_pages(path, file_type, Limits.from_dict(docs.real_limits()))


def assert_read_as_ocr(page: Any) -> None:
    text = [docs.normalise(line.text) for line in page.lines]
    assert page.text_source == "ocr"
    assert page.ocr_confidence is not None and 60 <= page.ocr_confidence <= 100
    assert all(line.confidence is not None and 0 <= line.confidence <= 100 for line in page.lines)
    for anchor in LAYOUT_ANCHORS:
        assert any(anchor in line for line in text), f"{anchor} not read"


@pytest.mark.parametrize("dpi", [150, 300, 600])
@pytest.mark.parametrize("layout", docs.LAYOUTS)
def test_m2_ac2_scanned_pdf_is_read_by_ocr_with_a_page_confidence(tmp_path: Path, layout: str, dpi: int) -> None:
    pages, version = read(docs.write(tmp_path, "scan.pdf", docs.scanned_pdf(layout, dpi)), "pdf")
    assert version and version.startswith("5.")
    (page,) = pages
    assert_read_as_ocr(page)
    assert page.warnings == ["ocr_fallback"] and page.rotation_corrected == 0


@pytest.mark.parametrize("file_type", ["png", "jpeg"])
@pytest.mark.parametrize("layout", docs.LAYOUTS)
def test_m2_ac2_photo_of_a_report_is_read_by_ocr(tmp_path: Path, layout: str, file_type: str) -> None:
    image = docs.render_source(layout, 200)
    data = docs.png_bytes(image) if file_type == "png" else docs.jpeg_bytes(image)
    pages, _ = read(docs.write(tmp_path, "photo.bin", data), file_type)
    (page,) = pages
    assert_read_as_ocr(page)
    assert page.warnings == []  # an image file is not an `ocr_fallback`


def test_m2_ac2_ocr_result_rows_stay_on_single_lines(tmp_path: Path) -> None:
    """Share of ground-truth rows read whole on one line by real OCR (reported, spec target is for clean text docs)."""
    found = expected = 0
    for layout in docs.LAYOUTS:
        pages, _ = read(docs.write(tmp_path, f"{layout}.pdf", docs.scanned_pdf(layout, 300)), "pdf")
        lines = [docs.normalise(line.text) for line in pages[0].lines]
        for snippet in docs.truth_snippets(layout):
            expected += 1
            test_name = snippet.split(" ")[0]
            found += any(
                test_name in line and (any(ch.isdigit() for ch in line) or "Negative" in line) for line in lines
            )
    print(
        f"AC2 measured: {found}/{expected} result rows have their name and a value (number or Negative) on one OCR line"
    )
    assert found / expected >= 0.9


def test_m2_ac2_the_scanned_pdf_text_matches_the_original_text_layer_loosely(tmp_path: Path) -> None:
    """OCR of the scan and the text layer of the original agree on the test names (sanity check of the OCR path)."""
    layout = "tabular"
    original, _ = read(str(docs.source_pdf(layout)), "pdf")
    scanned, _ = read(docs.write(tmp_path, "scan.pdf", docs.scanned_pdf(layout, 300)), "pdf")
    assert original[0].text_source == "pdf_text"
    names = [row.split(" 1")[0].split(" ")[0] for row in docs.truth_snippets(layout)]
    ocr_text = " ".join(line.text for line in scanned[0].lines)
    assert all(name in ocr_text for name in names)


# ---------------------------------------------------------------- through the real isolated worker


@pytest.mark.skipif(sys.platform != "win32", reason="isolated worker runs on Windows only as tested")
@pytest.mark.parametrize(
    ("builder", "file_type"),
    [
        pytest.param(lambda: docs.scanned_pdf("tabular", 150), "pdf", id="scanned-pdf"),
        pytest.param(lambda: docs.png_bytes(docs.render_source("ticket", 150)), "png", id="png"),
        pytest.param(lambda: docs.jpeg_bytes(docs.render_source("two_column", 150)), "jpeg", id="jpeg"),
    ],
)
def test_m2_ac2_through_run_isolated_returns_metadata_only(tmp_path: Path, builder: Any, file_type: str) -> None:
    path = docs.write(tmp_path, "doc.bin", builder())
    limits = docs.real_limits()
    outcome = run_isolated(
        TARGET,
        (path, file_type, limits),
        deadline_s=60,
        memory_cap_mb=1024,
        extra_env={"OMP_THREAD_LIMIT": "1", "TESSERACT_CMD": str(limits["tesseract_cmd"])},
    )
    assert outcome.ok, outcome.error_code
    result = outcome.value
    assert result["ok"] is True and result["page_count"] == 1
    (page,) = result["pages"]
    assert page["text_source"] == "ocr" and 60 <= page["ocr_confidence"] <= 100
    assert page["line_count"] > 10 and page["word_count"] > 50
    assert result["ocr"]["engine"] == "tesseract"
    assert "Hemoglobin" not in json.dumps(result)  # metadata only: no document text left the worker

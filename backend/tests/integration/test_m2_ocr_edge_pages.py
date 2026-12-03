"""M2-AC4/AC5/AC11 with REAL Tesseract: rotated, blank, low-resolution, noisy and mixed pages; timeout; missing data.

Marked `ocr`; skipped when no Tesseract is found. Synthetic documents only.
"""

import sys
import time
from pathlib import Path
from typing import Any

import psutil
import pytest

from app.isolation import run_isolated
from app.worker import ocr
from app.worker.extract import Limits, extract_document, extract_pages
from tests.support import extraction_docs as docs

pytestmark = [pytest.mark.ocr, docs.needs_tesseract]
TARGET = "app.worker.extract:extract_document"


def read_page(tmp_path: Path, image: Any, **limits: Any) -> Any:
    path = docs.write(tmp_path, "page.png", docs.png_bytes(image))
    pages, _ = extract_pages(path, "png", Limits.from_dict(docs.real_limits(**limits)))
    return pages[0]


def has_text(page: Any, *anchors: str) -> bool:
    text = " ".join(line.text for line in page.lines)
    return all(anchor in text for anchor in anchors)


@pytest.mark.parametrize("turned", [90, 180, 270])
def test_m2_ac5_rotated_page_is_auto_corrected_and_read(tmp_path: Path, turned: int) -> None:
    page = read_page(tmp_path, docs.rotated(docs.render_source("tabular", 150), turned))
    assert page.rotation_corrected == turned and page.warnings == ["rotation_corrected"]
    assert page.ocr_confidence is not None and page.ocr_confidence > 80
    assert has_text(page, "Hemoglobin", "Glucose")


def test_m2_ac5_upright_page_is_not_rotated(tmp_path: Path) -> None:
    page = read_page(tmp_path, docs.render_source("tabular", 150))
    assert page.rotation_corrected == 0 and page.warnings == []


def test_m2_ac5_blank_page_is_flagged_without_starting_tesseract(tmp_path: Path) -> None:
    result = extract_document(
        docs.write(tmp_path, "b.png", docs.png_bytes(docs.blank_image())), "png", docs.real_limits()
    )
    assert result["pages"][0]["warnings"] == ["blank_page"] and result["ocr"] is None


def test_m2_ac5_nearly_blank_scan_with_noise_is_handled_without_a_crash(tmp_path: Path) -> None:
    from PIL import Image

    noise = Image.effect_noise((1275, 1650), 6).convert("RGB")  # faint grain, no ink
    page = read_page(tmp_path, Image.blend(docs.blank_image(), noise, 0.2))
    assert "blank_page" in page.warnings or page.lines == [] or page.ocr_confidence is not None


def test_m2_ac5_very_low_resolution_image_is_flagged_and_does_not_crash(tmp_path: Path) -> None:
    page = read_page(tmp_path, docs.low_resolution_image())
    assert "low_resolution" in page.warnings and page.text_source == "ocr"


def test_m2_ac5_noisy_page_is_handled_without_a_crash(tmp_path: Path) -> None:
    result = extract_document(
        docs.write(tmp_path, "n.png", docs.png_bytes(docs.noisy_image())), "png", docs.real_limits()
    )
    assert result["ok"] is True
    page = result["pages"][0]
    assert page["text_source"] == "ocr" and (page["ocr_confidence"] is None or page["ocr_confidence"] < 90)


def test_m2_ac4_mixed_pdf_with_real_ocr(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "mixed.pdf", docs.mixed_pdf(("tabular",), ("ticket", "two_column"), dpi=150))
    pages, version = extract_pages(path, "pdf", Limits.from_dict(docs.real_limits()))
    assert [page.text_source for page in pages] == ["pdf_text", "ocr", "ocr"]
    assert pages[0].ocr_confidence is None and all(page.ocr_confidence for page in pages[1:])
    assert version is not None and has_text(pages[0], "Hemoglobin") and has_text(pages[2], "Hemoglobin")


# ---------------------------------------------------------------- timeout and availability


def test_m2_ac6_ocr_page_timeout_fires_on_a_slow_page_and_leaves_no_tesseract_behind() -> None:
    before = {child.pid for child in psutil.Process().children(recursive=True)}
    started = time.monotonic()
    with pytest.raises(ocr.OcrPageTimeout):
        ocr.ocr_page(docs.pure_noise_image(), docs.real_limits()["tesseract_cmd"], 0.3)
    assert time.monotonic() - started < 5
    time.sleep(0.3)
    leftovers = [c for c in psutil.Process().children(recursive=True) if c.pid not in before and c.is_running()]
    assert [c.name() for c in leftovers if "tesseract" in c.name().lower()] == []


def test_m2_ac6_document_with_a_slow_page_fails_as_extraction_failed(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "noise.png", docs.png_bytes(docs.pure_noise_image()))
    result = extract_document(path, "png", docs.real_limits(ocr_page_timeout_s=0.3))
    assert result == {"ok": False, "code": "extraction_failed"}


def test_m2_ac11_missing_eng_data_with_the_real_binary_is_ocr_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "tessdata"
    empty.mkdir()
    monkeypatch.setenv("TESSDATA_PREFIX", str(empty))
    path = docs.write(tmp_path, "scan.png", docs.png_bytes(docs.render_source("tabular", 100)))
    assert extract_document(path, "png", docs.real_limits()) == {"ok": False, "code": "ocr_unavailable"}


def test_m2_ac11_real_binary_reports_its_version() -> None:
    assert ocr.check_ocr_available(docs.real_limits()["tesseract_cmd"]).startswith("5.")


@pytest.mark.skipif(sys.platform != "win32", reason="isolated worker runs on Windows only as tested")
@pytest.mark.parametrize("turned", [90, 180])
def test_m2_ac5_rotated_page_through_run_isolated(tmp_path: Path, turned: int) -> None:
    path = docs.write(tmp_path, "r.png", docs.png_bytes(docs.rotated(docs.render_source("two_column", 150), turned)))
    limits = docs.real_limits()
    outcome = run_isolated(
        TARGET,
        (path, "png", limits),
        deadline_s=60,
        memory_cap_mb=1024,
        extra_env={"OMP_THREAD_LIMIT": "1", "TESSERACT_CMD": str(limits["tesseract_cmd"])},
    )
    assert outcome.ok, outcome.error_code
    (page,) = outcome.value["pages"]
    assert page["rotation_corrected"] == turned and page["warnings"] == ["rotation_corrected"]


@pytest.mark.skipif(sys.platform != "win32", reason="isolated worker runs on Windows only as tested")
def test_m2_ac11_wrong_tesseract_path_through_run_isolated(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "s.png", docs.png_bytes(docs.render_source("tabular", 100)))
    outcome = run_isolated(
        TARGET,
        (path, "png", docs.make_limits(docs.WRONG_TESSERACT)),
        deadline_s=60,
        memory_cap_mb=1024,
        extra_env={"OMP_THREAD_LIMIT": "1", "TESSERACT_CMD": docs.WRONG_TESSERACT},
    )
    assert outcome.ok and outcome.value == {"ok": False, "code": "ocr_unavailable"}

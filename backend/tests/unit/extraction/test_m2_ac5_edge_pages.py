"""M2-AC5: blank page, rotated page (90/180) and very low-resolution image are handled without a crash.

Warnings are recorded; rotation is auto-corrected or flagged. Stub engine here (no Tesseract needed); the same cases
against real Tesseract are in tests/integration/test_m2_ocr_edge_pages.py.
"""

from pathlib import Path

import pymupdf
import pytesseract
import pytest

from app.worker import pages as pages_module
from app.worker.extract import Limits, extract_document, extract_pages
from tests.support import extraction_docs as docs
from tests.support.extraction_docs import StubTesseract


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> StubTesseract:
    return docs.install_stub_tesseract(monkeypatch)


def run_png(tmp_path: Path, image: object, cmd: str = "stub", **limits: object) -> dict[str, object]:
    path = docs.write(tmp_path, "page.png", docs.png_bytes(image))  # type: ignore[arg-type]
    return extract_document(path, "png", docs.make_limits(cmd, **limits))


# ---------------------------------------------------------------- blank pages


def test_m2_ac5_blank_image_is_flagged_and_never_sent_to_tesseract(tmp_path: Path) -> None:
    result = run_png(tmp_path, docs.blank_image(), cmd=docs.WRONG_TESSERACT)  # OCR is not needed, so not even checked
    assert result["ok"] is True
    (page,) = result["pages"]  # type: ignore[attr-defined]
    assert page["warnings"] == ["blank_page"] and page["line_count"] == 0 and page["ocr_confidence"] is None
    assert result["warnings"] == ["blank_page", "no_text_found"]
    assert result["ocr"] is None


def test_m2_ac5_blank_pdf_page_is_flagged_and_needs_no_tesseract(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "blank.pdf", docs.blank_pdf(2))
    result = extract_document(path, "pdf", docs.make_limits(docs.WRONG_TESSERACT))
    assert result["ok"] is True and result["page_count"] == 2
    assert [p["warnings"] for p in result["pages"]] == [["ocr_fallback", "blank_page"]] * 2
    assert "no_text_found" in result["warnings"]


def test_m2_ac5_a_nearly_blank_scan_with_faint_noise_is_still_blank() -> None:
    image = docs.blank_image(400, 500)
    for x in range(0, 400, 7):
        image.putpixel((x, x), (235, 235, 235))  # specks far below the contrast of ink
    assert pages_module.is_blank(image)
    assert not pages_module.is_blank(docs.render_source("tabular", 100))


# ---------------------------------------------------------------- rotation


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_m2_ac5_rotation_found_by_tesseract_is_corrected_and_recorded(
    tmp_path: Path, stub: StubTesseract, degrees: int
) -> None:
    stub.osd = {"rotate": degrees, "orientation_conf": 11.0}
    image = docs.rotated(docs.render_source("tabular", 100), 360 - degrees if degrees != 180 else 180)
    (page,) = run_png(tmp_path, image)["pages"]  # type: ignore[attr-defined]
    assert page["rotation_corrected"] == degrees
    assert page["warnings"] == ["rotation_corrected"]
    sizes = [call[1]["size"] for call in stub.calls]
    upright = docs.render_source("tabular", 100).size
    assert sizes[-1] == upright  # the OCR call received the corrected (upright) image


def test_m2_ac5_unsure_rotation_is_flagged_not_corrected(tmp_path: Path, stub: StubTesseract) -> None:
    stub.osd = {"rotate": 90, "orientation_conf": 0.3}
    (page,) = run_png(tmp_path, docs.render_source("tabular", 100))["pages"]  # type: ignore[attr-defined]
    assert page["rotation_corrected"] == 0 and page["warnings"] == ["rotation_uncertain"]
    assert stub.calls[-1][1]["size"] == docs.render_source("tabular", 100).size


def test_m2_ac5_orientation_detection_failure_is_flagged_and_ocr_still_runs(
    tmp_path: Path, stub: StubTesseract
) -> None:
    stub.osd = pytesseract.TesseractError(1, "Too few characters. Skipping this page")
    (page,) = run_png(tmp_path, docs.render_source("tabular", 100))["pages"]  # type: ignore[attr-defined]
    assert page["warnings"] == ["rotation_uncertain"] and page["ocr_confidence"] == 80.0


def test_m2_ac5_a_text_layer_page_is_never_rotation_checked(tmp_path: Path, stub: StubTesseract) -> None:
    path = docs.write(tmp_path, "text.pdf", docs.source_pdf("tabular").read_bytes())
    (page,) = extract_document(path, "pdf", docs.make_limits("stub"))["pages"]
    assert page["rotation_corrected"] == 0 and stub.calls == []


# ---------------------------------------------------------------- low resolution and noise


def test_m2_ac5_very_low_resolution_image_is_flagged_and_still_processed(tmp_path: Path, stub: StubTesseract) -> None:
    result = run_png(tmp_path, docs.low_resolution_image())
    (page,) = result["pages"]  # type: ignore[attr-defined]
    assert result["ok"] is True and "low_resolution" in page["warnings"]
    assert page["text_source"] == "ocr"


def test_m2_ac5_normal_resolution_is_not_flagged(tmp_path: Path, stub: StubTesseract) -> None:
    (page,) = run_png(tmp_path, docs.render_source("tabular", 150))["pages"]  # type: ignore[attr-defined]
    assert "low_resolution" not in page["warnings"]


def test_m2_ac5_low_resolution_scan_inside_a_pdf_is_flagged(tmp_path: Path, stub: StubTesseract) -> None:
    data = docs.image_only_pdf([docs.low_resolution_image("tabular", 40)], 40)
    (page,) = extract_document(docs.write(tmp_path, "low.pdf", data), "pdf", docs.make_limits("stub"))["pages"]
    assert "ocr_fallback" in page["warnings"] and "low_resolution" in page["warnings"]
    low_dpi_on_page = docs.image_only_pdf([docs.render_source("tabular", 150)], 150)
    (ok_page,) = extract_document(docs.write(tmp_path, "ok.pdf", low_dpi_on_page), "pdf", docs.make_limits("stub"))[
        "pages"
    ]
    assert "low_resolution" not in ok_page["warnings"]


def test_m2_ac5_noisy_page_is_processed_without_a_crash(tmp_path: Path, stub: StubTesseract) -> None:
    result = run_png(tmp_path, docs.noisy_image())
    assert result["ok"] is True and result["pages"][0]["text_source"] == "ocr"  # type: ignore[index]


def test_m2_ac5_page_with_no_words_found_is_reported_as_no_text_found(tmp_path: Path, stub: StubTesseract) -> None:
    stub.rows = []
    result = run_png(tmp_path, docs.noisy_image())
    assert result["warnings"] == ["no_text_found"]
    assert result["pages"][0]["ocr_confidence"] is None and result["pages"][0]["line_count"] == 0  # type: ignore[index]


# ---------------------------------------------------------------- bounded rendering and image decoding


def test_m2_ac5_rendering_is_bounded_by_the_pixel_limit() -> None:
    with pymupdf.open(docs.source_pdf("tabular")) as doc:
        small = pages_module.render_page(doc[0], 300, 1_000_000)
        normal = pages_module.render_page(doc[0], 300, 25_000_000)
    assert small.width * small.height <= 1_000_000
    assert normal.size == (2550, 3300)  # unchanged when within the bound


def test_m2_ac5_render_dpi_is_only_ever_reduced() -> None:
    assert pages_module.bounded_dpi(612, 792, 300, 25_000_000) == 300
    assert pages_module.bounded_dpi(612, 792, 300, 1_000_000) < 300
    assert pages_module.bounded_dpi(612, 792, 100, 25_000_000) == 100


def test_m2_ac5_large_images_are_shrunk_to_the_pixel_limit(tmp_path: Path) -> None:
    path = docs.write(tmp_path, "big.png", docs.png_bytes(docs.blank_image(3000, 2000)))
    image = pages_module.load_image(path, 1_000_000)
    assert image.width * image.height <= 1_000_000 and abs(image.width / image.height - 1.5) < 0.01


def test_m2_ac5_only_the_first_frame_of_an_image_is_decoded(tmp_path: Path) -> None:
    from PIL import Image

    frames = [Image.new("RGB", (300, 200), colour) for colour in ((255, 0, 0), (0, 0, 255))]
    path = tmp_path / "anim.png"
    frames[0].save(path, "PNG", save_all=True, append_images=frames[1:])
    assert pages_module.load_image(str(path), 1_000_000).getpixel((5, 5)) == (255, 0, 0)


def test_m2_ac5_transparent_png_is_placed_on_white(tmp_path: Path) -> None:
    from PIL import Image

    path = tmp_path / "alpha.png"
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(path, "PNG")
    assert pages_module.load_image(str(path), 1_000_000).getpixel((1, 1)) == (255, 255, 255)


def test_m2_ac5_extract_pages_keeps_text_for_direct_tests(tmp_path: Path, stub: StubTesseract) -> None:
    path = docs.write(tmp_path, "page.png", docs.png_bytes(docs.render_source("tabular", 100)))
    (page,), version = extract_pages(path, "png", Limits.from_dict(docs.make_limits("stub")))
    assert [line.text for line in page.lines] == ["Stub words", "again"] and version == "5.4.0"

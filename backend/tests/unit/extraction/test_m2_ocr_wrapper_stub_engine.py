"""The OCR wrapper (`app.worker.ocr`, the only module that touches Tesseract) tested against a STUB engine.

These tests need no Tesseract install: the stub returns scripted `image_to_data` / `image_to_osd` answers.
"""

import pytesseract
import pytest
from PIL import Image

from app.worker import ocr
from tests.support import extraction_docs as docs
from tests.support.extraction_docs import StubTesseract

IMAGE = Image.new("RGB", (200, 100), (255, 255, 255))


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> StubTesseract:
    return docs.install_stub_tesseract(monkeypatch)


def test_ocr_page_returns_lines_with_per_line_and_page_mean_word_confidence(stub: StubTesseract) -> None:
    result = ocr.ocr_page(IMAGE, "tess", 7)
    assert [line.text for line in result.lines] == ["Stub words", "again"]
    assert [line.confidence for line in result.lines] == [85.0, 70.0]
    assert result.confidence == pytest.approx(80.0)  # mean of the three WORD confidences, not of the lines


def test_ocr_page_drops_the_minus_one_structure_rows_and_blank_words(stub: StubTesseract) -> None:
    stub.rows = [("real", 95.0, 0), ("   ", 90.0, 0), ("ghost", -1, 0)]
    result = ocr.ocr_page(IMAGE, "tess", 7)
    assert [line.text for line in result.lines] == ["real"]
    assert result.confidence == 95.0  # -1 never drags the mean down


def test_ocr_page_with_no_words_has_no_confidence(stub: StubTesseract) -> None:
    stub.rows = []
    result = ocr.ocr_page(IMAGE, "tess", 7)
    assert result.lines == [] and result.confidence is None


def test_ocr_page_passes_the_per_page_timeout_and_the_command_to_tesseract(stub: StubTesseract) -> None:
    ocr.ocr_page(IMAGE, "C:\\somewhere\\tesseract.exe", 12.5)
    (_, kwargs) = stub.calls[0]
    assert kwargs["timeout"] == 12.5 and kwargs["lang"] == "eng"
    assert stub.pytesseract.tesseract_cmd == "C:\\somewhere\\tesseract.exe"


def test_ocr_page_timeout_becomes_a_typed_page_timeout_without_the_message(stub: StubTesseract) -> None:
    stub.data_error = RuntimeError("Tesseract process timeout CANARY-text")
    with pytest.raises(ocr.OcrPageTimeout) as caught:
        ocr.ocr_page(IMAGE, "tess", 1)
    assert "CANARY" not in str(caught.value) and caught.value.args == ()


def test_ocr_page_missing_binary_is_unavailable(stub: StubTesseract) -> None:
    stub.data_error = pytesseract.TesseractNotFoundError()
    with pytest.raises(ocr.OcrUnavailable):
        ocr.ocr_page(IMAGE, "tess", 1)


def test_ocr_page_tesseract_error_is_a_typed_failure_without_the_message(stub: StubTesseract) -> None:
    stub.data_error = pytesseract.TesseractError(1, "CANARY-text from tesseract")
    with pytest.raises(ocr.OcrFailed) as caught:
        ocr.ocr_page(IMAGE, "tess", 1)
    assert "CANARY" not in str(caught.value)


@pytest.mark.parametrize(
    ("osd", "expected"),
    [
        ({"rotate": 90, "orientation_conf": 12.0}, ocr.Rotation(90, False)),
        ({"rotate": 180, "orientation_conf": 5.0}, ocr.Rotation(180, False)),
        ({"rotate": 0, "orientation_conf": 9.0}, ocr.Rotation(0, False)),
        ({"rotate": 90, "orientation_conf": 0.4}, ocr.Rotation(0, True)),  # not sure: flagged, never "corrected"
        ({"rotate": 45, "orientation_conf": 9.0}, ocr.Rotation(0, True)),  # not a quarter turn
        (pytesseract.TesseractError(1, "Too few characters"), ocr.Rotation(0, True)),  # blank page
    ],
)
def test_detect_rotation(stub: StubTesseract, osd: object, expected: ocr.Rotation) -> None:
    stub.osd = osd  # type: ignore[assignment]
    assert ocr.detect_rotation(IMAGE, "tess", 5) == expected


def test_detect_rotation_timeout_is_a_page_timeout(stub: StubTesseract) -> None:
    stub.osd = RuntimeError("Tesseract process timeout")
    with pytest.raises(ocr.OcrPageTimeout):
        ocr.detect_rotation(IMAGE, "tess", 5)


def test_apply_rotation_turns_the_page_clockwise_and_swaps_the_sides() -> None:
    marked = Image.new("RGB", (40, 20), (255, 255, 255))
    marked.putpixel((0, 0), (0, 0, 0))  # top-left corner
    turned = ocr.apply_rotation(marked, ocr.Rotation(90, False))
    assert turned.size == (20, 40)
    assert turned.getpixel((19, 0)) == (0, 0, 0)  # clockwise: top-left goes to top-right
    assert ocr.apply_rotation(marked, ocr.Rotation(0, True)) is marked


def test_check_ocr_available_returns_the_version(stub: StubTesseract) -> None:
    assert ocr.check_ocr_available("tess") == "5.4.0"


def test_check_ocr_available_rejects_missing_eng_data(stub: StubTesseract) -> None:
    stub.languages = ["osd"]
    with pytest.raises(ocr.OcrUnavailable):
        ocr.check_ocr_available("tess")


def test_check_ocr_available_rejects_a_missing_binary(monkeypatch: pytest.MonkeyPatch, stub: StubTesseract) -> None:
    def refuse() -> str:
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(stub, "get_tesseract_version", refuse)
    with pytest.raises(ocr.OcrUnavailable):
        ocr.check_ocr_available("tess")


def test_resolve_command_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESSERACT_CMD", "from-env")
    assert ocr.resolve_command("explicit") == "explicit"
    assert ocr.resolve_command("") == "from-env"
    monkeypatch.delenv("TESSERACT_CMD")
    assert ocr.resolve_command("") == "tesseract"

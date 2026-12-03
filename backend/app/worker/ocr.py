"""The ONLY module that touches Tesseract (ADR-22): `ocr_page`, `detect_rotation` and the availability check.

Runs inside the isolated worker. Raises typed exceptions and never lets Tesseract's own messages out (they can echo
document content). Confidence is Tesseract's per-WORD confidence only (0-100, ADR-23); the -1 entries Tesseract emits
for layout structure (blocks, lines) are dropped. One Tesseract process is started at a time (the job allows one
child, ADR-19); nothing here runs OCR in parallel.
"""

import os
from dataclasses import dataclass

import pytesseract
from PIL import Image

from app.worker.layout import Line, Word, mean_confidence, reconstruct_lines

LANGUAGE = "eng"
ROTATIONS = (0, 90, 180, 270)
MIN_ORIENTATION_CONFIDENCE = 2.0  # Tesseract OSD confidence below this means "not sure"; measured in the OCR tests


class OcrUnavailable(Exception):
    """Tesseract or its `eng` data is missing or unusable (M2-AC11). Carries no message."""


class OcrPageTimeout(Exception):
    """One OCR call exceeded the per-page timeout. Decision: the whole document then fails as `extraction_failed`."""


class OcrFailed(Exception):
    """Tesseract ran but did not produce a result. Carries no message."""


@dataclass(frozen=True)
class OcrResult:
    """Lines (with per-line mean word confidence) and the page mean word confidence (None when no word was read)."""

    lines: list[Line]
    confidence: float | None


@dataclass(frozen=True)
class Rotation:
    """Clockwise degrees needed to make the page upright; `uncertain` when Tesseract could not tell."""

    degrees: int
    uncertain: bool


def resolve_command(tesseract_cmd: str) -> str:
    """The configured path, else `TESSERACT_CMD` from the environment, else `tesseract` (looked up on PATH)."""
    return tesseract_cmd or os.environ.get("TESSERACT_CMD", "") or "tesseract"


def use_command(tesseract_cmd: str) -> None:
    """Point pytesseract at the binary (module-level setting inside pytesseract; the worker is single-threaded)."""
    pytesseract.pytesseract.tesseract_cmd = resolve_command(tesseract_cmd)


def check_ocr_available(tesseract_cmd: str) -> str:
    """Return the Tesseract version string, or raise OcrUnavailable if the binary or the `eng` data cannot be used."""
    use_command(tesseract_cmd)
    try:
        version = str(pytesseract.get_tesseract_version())
        languages = pytesseract.get_languages()
    except Exception as exc:  # binary missing, not executable, broken install: all mean the same to the caller
        raise OcrUnavailable from exc
    if LANGUAGE not in languages:
        raise OcrUnavailable
    return version


def words_from_data(data: dict[str, list[object]]) -> list[Word]:
    """Word boxes from `image_to_data` output: word rows only, blank text dropped, -1 confidences dropped."""
    words: list[Word] = []
    for index, raw_text in enumerate(data["text"]):
        text = str(raw_text).strip()
        confidence = float(str(data["conf"][index]))
        if not text or confidence < 0:
            continue
        left, top = float(str(data["left"][index])), float(str(data["top"][index]))
        width, height = float(str(data["width"][index])), float(str(data["height"][index]))
        words.append(Word(text, left, top, left + width, top + height, confidence))
    return words


def ocr_page(image: Image.Image, tesseract_cmd: str, timeout_s: float) -> OcrResult:
    """OCR one page image. Raises OcrPageTimeout past `timeout_s`, OcrUnavailable if Tesseract is missing."""
    use_command(tesseract_cmd)
    try:
        data = pytesseract.image_to_data(image, lang=LANGUAGE, output_type=pytesseract.Output.DICT, timeout=timeout_s)
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailable from exc
    except pytesseract.TesseractError as exc:  # before RuntimeError: TesseractError is a subclass of it
        raise OcrFailed from exc
    except RuntimeError as exc:  # what is left of RuntimeError is pytesseract's "Tesseract process timeout"
        raise OcrPageTimeout from exc
    words = words_from_data(data)
    return OcrResult(lines=reconstruct_lines(words), confidence=mean_confidence(words))


def detect_rotation(image: Image.Image, tesseract_cmd: str, timeout_s: float) -> Rotation:
    """Ask Tesseract's orientation detection (OSD) how far the page is turned.

    Too few characters (a blank or near-blank page), missing `osd` data, or a low-confidence answer all give
    `Rotation(0, uncertain=True)`: the page is then OCRed as it is and flagged, never silently "corrected".
    """
    use_command(tesseract_cmd)
    try:
        osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT, timeout=timeout_s)
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailable from exc
    except pytesseract.TesseractError:  # before RuntimeError: TesseractError is a subclass of it
        return Rotation(0, uncertain=True)
    except RuntimeError as exc:
        raise OcrPageTimeout from exc
    degrees, confidence = int(osd.get("rotate", 0)), float(osd.get("orientation_conf", 0))
    if degrees not in ROTATIONS or confidence < MIN_ORIENTATION_CONFIDENCE:
        return Rotation(0, uncertain=True)
    return Rotation(degrees, uncertain=False)


def apply_rotation(image: Image.Image, rotation: Rotation) -> Image.Image:
    """The image turned clockwise by `rotation.degrees` (Pillow's `rotate` is counter-clockwise, hence the sign)."""
    return image.rotate(-rotation.degrees, expand=True, fillcolor=(255, 255, 255)) if rotation.degrees else image

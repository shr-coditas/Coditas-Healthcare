"""Text extraction inside the isolated worker (M2, ADR-19/22/23). Imports no database or HTTP client (M1-AC9).

`extract_document(path, file_type, limits)` is what the supervisor runs through `run_isolated`. It returns METADATA
ONLY (06 "M2 detailed design"): there is no field for text, so nothing a document says can leave the worker.
`extract_pages` is the same pipeline that keeps the text, for the direct-call tests only.

Per-page decision (AC4): a PDF page with at least `sparse_text_min_chars` characters in its text layer is `pdf_text`;
any other PDF page and every image file is rendered and OCRed (`ocr`). A PDF page that fell back records `ocr_fallback`.

Failure mapping (the only two codes this function returns, never a message):
  - Tesseract or `eng` data unusable, and a page actually needs OCR  -> `ocr_unavailable` (a text-only PDF still works)
  - an OCR call exceeds `ocr_page_timeout_s` -> the WHOLE document fails as `extraction_failed`: a partial result with
    a silently missing page would be worse than a clear failure, and the document deadline stays the supervisor's job
  - anything unexpected -> `extraction_failed`; MemoryError is re-raised so the isolation layer reports
    `worker_memory_exceeded`
"""

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pymupdf
from PIL import Image

from app.worker.layout import Line, reconstruct_lines
from app.worker.ocr import (
    OcrUnavailable,
    apply_rotation,
    check_ocr_available,
    detect_rotation,
    ocr_page,
)
from app.worker.pages import (
    LOW_DPI,
    estimate_image_dpi,
    estimate_source_dpi,
    extract_text_layer,
    is_blank,
    load_image,
    render_dpi_for,
    render_page,
)

logger = logging.getLogger(__name__)

PDF_TYPES = frozenset({"pdf"})
IMAGE_TYPES = frozenset({"png", "jpeg", "jpg"})
PAGE_WARNINGS = ("blank_page", "low_resolution", "rotation_corrected", "rotation_uncertain", "ocr_fallback")
DOCUMENT_WARNINGS = (*PAGE_WARNINGS, "no_text_found")
FAILURE_CODES = ("ocr_unavailable", "extraction_failed")


@dataclass(frozen=True)
class Limits:
    """The plain-JSON limits the supervisor passes. Built here, so the worker never reads application settings."""

    render_dpi: int
    max_render_pixels: int
    sparse_text_min_chars: int
    ocr_page_timeout_s: float
    tesseract_cmd: str

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Limits":
        """Validate and convert; a missing key or a non-positive number raises (-> `extraction_failed`)."""
        limits = cls(
            render_dpi=int(raw["render_dpi"]),
            max_render_pixels=int(raw["max_render_pixels"]),
            sparse_text_min_chars=int(raw["sparse_text_min_chars"]),
            ocr_page_timeout_s=float(raw["ocr_page_timeout_s"]),
            tesseract_cmd=str(raw.get("tesseract_cmd") or ""),
        )
        if min(limits.render_dpi, limits.max_render_pixels, limits.ocr_page_timeout_s) <= 0:
            raise ValueError("limits must be positive")
        return limits


@dataclass
class OcrRuntime:
    """Per-document OCR state: Tesseract is checked once, the first time a page really needs it (AC11)."""

    limits: Limits
    version: str | None = None

    def require(self) -> str:
        if self.version is None:
            self.version = check_ocr_available(self.limits.tesseract_cmd)
        return self.version


@dataclass
class PageResult:
    """One page: the text (kept only for direct-call tests) plus the metadata that may leave the worker."""

    page_no: int
    text_source: str
    lines: list[Line]
    ocr_confidence: float | None
    rotation_corrected: int = 0
    warnings: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def metadata(self) -> dict[str, Any]:
        """The page entry of the contract: counts and codes only, no text."""
        return {
            "page_no": self.page_no,
            "text_source": self.text_source,
            "ocr_confidence": None if self.ocr_confidence is None else round(self.ocr_confidence, 1),
            "line_count": len(self.lines),
            "word_count": sum(line.word_count for line in self.lines),
            "rotation_corrected": self.rotation_corrected,
            "warnings": list(self.warnings),
            "duration_ms": self.duration_ms,
        }


def elapsed_ms(started: float) -> int:
    """Whole milliseconds since `started` (a `time.perf_counter()` value)."""
    return int((time.perf_counter() - started) * 1000)


# ---------------------------------------------------------------- one page


def text_layer_page(page_no: int, lines: list[Line]) -> PageResult:
    """A page read from the PDF text layer (no OCR, no confidence)."""
    return PageResult(page_no, "pdf_text", lines, ocr_confidence=None)


def blank_ocr_page(page_no: int, warnings: list[str]) -> PageResult:
    """A page with no ink: nothing to read, so Tesseract is not needed or started."""
    return PageResult(page_no, "ocr", [], None, warnings=[*warnings, "blank_page"])


def ocr_image(page_no: int, image: Image.Image, warnings: list[str], runtime: OcrRuntime) -> PageResult:
    """Blank check, then rotation detection/correction, then OCR of one page image."""
    if is_blank(image):
        return blank_ocr_page(page_no, warnings)
    runtime.require()
    limits = runtime.limits
    rotation = detect_rotation(image, limits.tesseract_cmd, limits.ocr_page_timeout_s)
    if rotation.uncertain:
        warnings = [*warnings, "rotation_uncertain"]
    elif rotation.degrees:
        warnings = [*warnings, "rotation_corrected"]
        image = apply_rotation(image, rotation)
    result = ocr_page(image, limits.tesseract_cmd, limits.ocr_page_timeout_s)
    return PageResult(page_no, "ocr", result.lines, result.confidence, rotation.degrees, warnings)


def low_resolution_warning(dpi: float | None) -> list[str]:
    """`["low_resolution"]` when the source resolution is known and below the threshold."""
    return ["low_resolution"] if dpi is not None and dpi < LOW_DPI else []


def process_pdf_page(page: pymupdf.Page, page_no: int, runtime: OcrRuntime) -> PageResult:
    """Text layer if it holds enough characters, else render and OCR the page (warning `ocr_fallback`)."""
    limits = runtime.limits
    lines = reconstruct_lines(extract_text_layer(page))
    if sum(len(line.text.replace(" ", "")) for line in lines) >= limits.sparse_text_min_chars:
        return text_layer_page(page_no, lines)
    source_dpi = estimate_source_dpi(page)
    warnings = ["ocr_fallback", *low_resolution_warning(source_dpi)]
    image = render_page(page, render_dpi_for(limits.render_dpi, source_dpi), limits.max_render_pixels)
    return ocr_image(page_no, image, warnings, runtime)


def process_image_file(path: str, runtime: OcrRuntime) -> PageResult:
    """An image file is one page: decode the first frame and OCR it."""
    image = load_image(path, runtime.limits.max_render_pixels)
    return ocr_image(1, image, low_resolution_warning(estimate_image_dpi(image)), runtime)


def timed(started: float, result: PageResult) -> PageResult:
    """Stamp the page's wall-clock duration."""
    result.duration_ms = elapsed_ms(started)
    return result


# ---------------------------------------------------------------- whole document


def extract_pages(path: str, file_type: str, limits: Limits) -> tuple[list[PageResult], str | None]:
    """Run the per-page decision over a document. Returns the pages (WITH text) and the Tesseract version if used."""
    runtime = OcrRuntime(limits)
    if file_type in IMAGE_TYPES:
        started = time.perf_counter()
        return [timed(started, process_image_file(path, runtime))], runtime.version
    if file_type not in PDF_TYPES:
        raise ValueError("unsupported file type")
    pymupdf.TOOLS.mupdf_display_errors(False)
    pages: list[PageResult] = []
    with pymupdf.open(path) as doc:
        for index in range(doc.page_count):
            started = time.perf_counter()
            pages.append(timed(started, process_pdf_page(doc.load_page(index), index + 1, runtime)))
    return pages, runtime.version


def document_warnings(pages: list[PageResult]) -> list[str]:
    """Warning codes present on any page (in the fixed order of DOCUMENT_WARNINGS) plus `no_text_found`."""
    present = {code for page in pages for code in page.warnings}
    if not any(page.lines for page in pages):
        present.add("no_text_found")
    return [code for code in DOCUMENT_WARNINGS if code in present]


def build_result(path: str, file_type: str, raw_limits: Mapping[str, Any]) -> dict[str, Any]:
    """The success answer: metadata only."""
    pages, version = extract_pages(path, file_type, Limits.from_dict(raw_limits))
    return {
        "ok": True,
        "page_count": len(pages),
        "pages": [page.metadata() for page in pages],
        "warnings": document_warnings(pages),
        "ocr": None if version is None else {"engine": "tesseract", "version": version},
    }


def extract_document(path: str, file_type: str, limits: Mapping[str, Any]) -> dict[str, Any]:
    """Worker target: extract a document and return metadata only, or `{"ok": False, "code": ...}`."""
    try:
        return build_result(path, file_type, limits)
    except OcrUnavailable:
        return {"ok": False, "code": "ocr_unavailable"}
    except MemoryError:
        raise
    except Exception as exc:
        logger.warning("extraction failed error_type=%s", type(exc).__name__)  # type only: messages may hold text
        return {"ok": False, "code": "extraction_failed"}

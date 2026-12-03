"""Intake open-test: runs INSIDE the isolated worker (ADR-19). Imports no database or HTTP client (M1-AC9).

Implements the rules of specs/06 "M1 intake rules": the nine PDF damage signals and the layered image-bomb handling.
It only ever returns codes: no exception text and no file content leave this module.
"""

import contextlib
import io
import re
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image

PDF_SIGNATURE = b"%PDF-"
IMAGE_FORMATS = {"jpeg": "JPEG", "png": "PNG"}
RENDER_DPI = 20
ACTIVE_CONTENT = re.compile(r"/(JS|JavaScript|EmbeddedFiles?|Filespec|FileAttachment)(?![A-Za-z0-9])")


class Rejection(Exception):
    """The file is refused. `code` is the typed rejection code; `signal` names which check fired (codes only)."""

    def __init__(self, code: str, signal: str) -> None:
        super().__init__(code)
        self.code = code
        self.signal = signal


@contextlib.contextmanager
def parser_errors(signal: str) -> Iterator[None]:
    """Turn any parser failure into `corrupt_file`, except the ones that mean something else."""
    try:
        yield
    except (Rejection, MemoryError):
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise Rejection("image_too_large", "pillow_guard") from exc
    except Exception as exc:
        raise Rejection("corrupt_file", signal) from exc


# ---------------------------------------------------------------- PDF


def require_pdf_structure(doc: pymupdf.Document, max_pages: int) -> None:
    """Signals 3-6: is a PDF, not encrypted, not repaired, between 1 and `max_pages` pages."""
    if not doc.is_pdf:
        raise Rejection("corrupt_file", "not_pdf")
    if doc.needs_pass or doc.is_encrypted or doc.xref_get_key(-1, "Encrypt")[0] != "null":
        raise Rejection("encrypted_pdf", "encrypted")
    if doc.is_repaired:
        raise Rejection("corrupt_file", "repaired")
    if doc.page_count < 1:
        raise Rejection("corrupt_file", "no_pages")
    if doc.page_count > max_pages:
        raise Rejection("too_many_pages", "page_limit")


def require_no_active_content(doc: pymupdf.Document) -> None:
    """Signal 7: look at every indirect object, not only the catalog, for JavaScript and embedded files."""
    for xref in range(1, doc.xref_length()):
        with parser_errors("object_error"):
            description = doc.xref_object(xref, compressed=False)
        if ACTIVE_CONTENT.search(description):
            raise Rejection("pdf_active_content", "active_content")


def load_every_page(doc: pymupdf.Document) -> None:
    """Signal 8: text extraction and a small render for every page (corrupt image data only shows on render)."""
    for index in range(doc.page_count):
        with parser_errors("page_error"):
            page = doc.load_page(index)
            page.get_text("words")
            page.get_pixmap(dpi=RENDER_DPI, alpha=False)


def require_no_warnings() -> None:
    """Signal 9 (strict mode): any MuPDF warning or error text raised since the log was cleared rejects the file."""
    if pymupdf.TOOLS.mupdf_warnings():
        raise Rejection("corrupt_file", "mupdf_warning")


def open_pdf(data: bytes) -> pymupdf.Document:
    """Signals 1-2: the signature is at byte zero and the document opens. Clears MuPDF's warning log first."""
    if not data.startswith(PDF_SIGNATURE):
        raise Rejection("unsupported_type", "pdf_signature")
    pymupdf.TOOLS.mupdf_display_errors(False)
    pymupdf.TOOLS.mupdf_warnings()
    with parser_errors("open_failed"):
        return pymupdf.open(stream=data, filetype="pdf")


def check_pdf(data: bytes, limits: dict[str, int]) -> int:
    """Apply the nine PDF signals in order; return the page count if none fires."""
    doc = open_pdf(data)
    try:
        with parser_errors("structure_error"):
            require_pdf_structure(doc, limits["max_pdf_pages"])
            require_no_active_content(doc)
            load_every_page(doc)
        require_no_warnings()
        return int(doc.page_count)
    finally:
        doc.close()


# ---------------------------------------------------------------- images


@contextlib.contextmanager
def pillow_guard(max_pixels: int) -> Iterator[None]:
    """Layer 2: Pillow's own limit set to ours, with its warning turned into an error (restored afterwards).

    Pillow only warns between 1x and 2x its limit and errors above 2x, so the warning must be made fatal.
    """
    previous = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            yield
    finally:
        Image.MAX_IMAGE_PIXELS = previous


def check_header_pixels(image: Image.Image, max_pixels: int) -> None:
    """Layer 1: width x height from the header, as a Python integer, before anything is decoded."""
    if image.width * image.height > max_pixels:
        raise Rejection("image_too_large", "header_pixels")


def open_image(data: bytes) -> Image.Image:
    """Open lazily: only the header is read, so truncation and bad checksums are NOT noticed here."""
    with parser_errors("image_open_failed"):
        return Image.open(io.BytesIO(data))


def check_header_facts(image: Image.Image, file_type: str, max_pixels: int) -> None:
    """Layers 1 and 3 on an opened image: expected format, pixel count from the header, a single frame."""
    if image.format != IMAGE_FORMATS[file_type]:
        raise Rejection("unsupported_type", "format_mismatch")
    check_header_pixels(image, max_pixels)
    if getattr(image, "n_frames", 1) > 1:
        raise Rejection("unsupported_type", "multi_frame")


def check_image(data: bytes, file_type: str, limits: dict[str, int]) -> int:
    """Layers 1-4. Images count as one page.

    `verify()` checks PNG chunk checksums and truncation (and does nothing for JPEG); `load()` decodes the pixels
    (and is the only check for JPEG) but does not check PNG chunk checksums. Both are needed; each invalidates the
    image object, hence the second open.
    """
    with pillow_guard(limits["max_image_pixels"]):
        with open_image(data) as image:
            check_header_facts(image, file_type, limits["max_image_pixels"])
            with parser_errors("verify_failed"):
                image.verify()
        with open_image(data) as image, parser_errors("decode_failed"):
            image.load()
    return 1


# ---------------------------------------------------------------- entry point


def check_file(path: str, file_type: str, limits: dict[str, int]) -> dict[str, Any]:
    """The function the worker runs: `{"ok": True, "page_count": n}` or `{"ok": False, "code": ..., "signal": ...}`."""
    try:
        data = Path(path).read_bytes()
        if not data:
            raise Rejection("empty_file", "zero_bytes")
        if file_type == "pdf":
            return {"ok": True, "page_count": check_pdf(data, limits)}
        if file_type in IMAGE_FORMATS:
            return {"ok": True, "page_count": check_image(data, file_type, limits)}
        raise Rejection("unsupported_type", "unknown_file_type")
    except Rejection as rejection:
        return {"ok": False, "code": rejection.code, "signal": rejection.signal}

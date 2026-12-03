"""Builders for the M2 extraction tests. Everything is made at test time from the committed SYNTHETIC lab reports
(backend/tests/data/synthetic): scanned PDFs, photos, rotated/blank/low-resolution/noisy pages and a mixed PDF.
Nothing here contains real patient data, and nothing is committed except those source files.
"""

import io
import json
import os
import re
import shutil
import types
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from PIL import Image

SYNTHETIC_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
LAYOUTS = ("tabular", "two_column", "ticket")
DEFAULT_TESSERACT = (
    Path.home() / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe"  # per-user Windows installer
)
WRONG_TESSERACT = r"C:\definitely\not\installed\tesseract.exe"


# ---------------------------------------------------------------- limits and Tesseract discovery


def make_limits(tesseract_cmd: str = "", **overrides: Any) -> dict[str, Any]:
    """The plain-JSON limits the supervisor passes to `extract_document` (defaults of specs/06 M2)."""
    limits: dict[str, Any] = {
        "render_dpi": 300,
        "max_render_pixels": 25_000_000,
        "sparse_text_min_chars": 30,
        "ocr_page_timeout_s": 20,
        "tesseract_cmd": tesseract_cmd,
    }
    return {**limits, **overrides}


def find_tesseract() -> str | None:
    """A working-looking Tesseract path: `TESSERACT_CMD`, then PATH, then the default per-user location, else None."""
    configured = os.environ.get("TESSERACT_CMD", "")
    for candidate in (configured, shutil.which("tesseract") or "", str(DEFAULT_TESSERACT)):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


TESSERACT = find_tesseract()
needs_tesseract = pytest.mark.skipif(
    TESSERACT is None,
    reason="Tesseract not found: set TESSERACT_CMD, put it on PATH, or install it (see tools/env_check.py)",
)


def real_limits(**overrides: Any) -> dict[str, Any]:
    """Limits that point at the real Tesseract (only call from tests marked `needs_tesseract`)."""
    assert TESSERACT is not None
    return make_limits(TESSERACT, **overrides)


# ---------------------------------------------------------------- the synthetic source documents


def source_pdf(layout: str, page: int = 1) -> Path:
    """Path of the committed synthetic text PDF for a layout (`page` 1 or 2 = patient 1 or 2)."""
    return SYNTHETIC_DIR / f"m0-{layout}-p{page}.pdf"


def truth_snippets(layout: str, page: int = 1) -> list[str]:
    """The expected result rows (their printed text) from the manually verified `.truth.json`."""
    truth = json.loads((SYNTHETIC_DIR / f"m0-{layout}-p{page}.truth.json").read_text(encoding="utf-8"))
    return [row["provenance"]["snippet"] for row in truth["results"]]


def phi_values(layout: str, page: int = 1) -> list[str]:
    """Every planted identifier string of the document (from `.phi.json`), for canary checks."""
    raw = json.loads((SYNTHETIC_DIR / f"m0-{layout}-p{page}.phi.json").read_text(encoding="utf-8"))
    found: list[str] = []

    def collect(node: Any) -> None:
        if isinstance(node, str):
            found.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(raw)
    return [value for value in found if len(value) >= 4]


def normalise(text: str) -> str:
    """Collapse whitespace runs to one space (the truth snippets use single spaces)."""
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- images


def render_source(layout: str, dpi: int, page: int = 1) -> Image.Image:
    """The synthetic page rasterised at `dpi`: a perfect 'scan'."""
    with pymupdf.open(source_pdf(layout, page)) as doc:
        pixmap = doc[0].get_pixmap(dpi=dpi, alpha=False)
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def png_bytes(image: Image.Image) -> bytes:
    """PNG encoding of an image."""
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def jpeg_bytes(image: Image.Image, quality: int = 85) -> bytes:
    """JPEG encoding of an image."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


def rotated(image: Image.Image, degrees: int) -> Image.Image:
    """The page photographed turned by `degrees` (counter-clockwise, canvas enlarged)."""
    return image.rotate(degrees, expand=True, fillcolor=(255, 255, 255))


def blank_image(width: int = 1275, height: int = 1650) -> Image.Image:
    """A clean white page."""
    return Image.new("RGB", (width, height), (255, 255, 255))


def low_resolution_image(layout: str = "tabular", dpi: int = 36) -> Image.Image:
    """The page at a resolution far too low to be read well (about 400 x 300 pixels)."""
    return render_source(layout, dpi)


def noisy_image(layout: str = "tabular", dpi: int = 150, amount: float = 0.5) -> Image.Image:
    """The page with heavy random speckle blended over it."""
    page = render_source(layout, dpi)
    noise = Image.effect_noise(page.size, 90).convert("RGB")
    return Image.blend(page, noise, amount)


def pure_noise_image(width: int = 2400, height: int = 3000) -> Image.Image:
    """A large page of pure noise: the 'large noisy page' that makes OCR slow."""
    return Image.effect_noise((width, height), 100).convert("RGB")


# ---------------------------------------------------------------- PDFs


def image_only_pdf(images: list[Image.Image], dpi: int) -> bytes:
    """A PDF whose pages are nothing but the given pictures (a scan): no text layer at all."""
    doc = pymupdf.open()
    for image in images:
        page = doc.new_page(width=image.width * 72 / dpi, height=image.height * 72 / dpi)
        page.insert_image(page.rect, stream=png_bytes(image))
    return doc.tobytes()


def scanned_pdf(layout: str, dpi: int, page: int = 1) -> bytes:
    """The synthetic text PDF turned into an image-only PDF scanned at `dpi`."""
    return image_only_pdf([render_source(layout, dpi, page)], dpi)


def mixed_pdf(text_pages: tuple[str, ...], scanned_pages: tuple[str, ...], dpi: int = 150) -> bytes:
    """Text pages first (from the synthetic PDFs), then scanned pages (rendered at `dpi`): [text..., scan...]."""
    doc = pymupdf.open()
    for layout in text_pages:
        with pymupdf.open(source_pdf(layout)) as source:
            doc.insert_pdf(source)
    for layout in scanned_pages:
        scan = pymupdf.open("pdf", scanned_pdf(layout, dpi))
        doc.insert_pdf(scan)
        scan.close()
    return doc.tobytes()


def blank_pdf(pages: int = 1) -> bytes:
    """A PDF whose pages carry nothing at all."""
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page()
    return doc.tobytes()


# ---------------------------------------------------------------- stub Tesseract (unit tests need no install)


class StubTesseract:
    """Stands in for the pytesseract module inside `app.worker.ocr`: scripted answers, calls recorded."""

    Output: Any = None
    TesseractNotFoundError: Any = None
    TesseractError: Any = None
    pytesseract: Any = None  # `use_command` sets `tesseract_cmd` on this

    def __init__(self) -> None:
        self.rows: list[tuple[str, float, int]] = [("Stub", 90.0, 0), ("words", 80.0, 0), ("again", 70.0, 1)]
        self.osd: dict[str, Any] | Exception = {"rotate": 0, "orientation_conf": 10.0}
        self.data_error: Exception | None = None
        self.version = "5.4.0"
        self.languages = ["eng", "osd"]
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get_tesseract_version(self) -> str:
        return self.version

    def get_languages(self) -> list[str]:
        return list(self.languages)

    def image_to_data(self, image: Image.Image, **kwargs: Any) -> dict[str, list[Any]]:
        self.calls.append(("data", {**kwargs, "size": image.size}))
        if self.data_error is not None:
            raise self.data_error
        data: dict[str, list[Any]] = {k: [] for k in ("text", "conf", "left", "top", "width", "height")}
        data["text"].append("")  # a structural row, as Tesseract emits for blocks and lines
        for key, value in zip(data, ("", -1, 0, 0, 100, 100), strict=True):
            if key != "text":
                data[key].append(value)
        counters: dict[int, int] = {}
        for text, confidence, line in self.rows:
            index = counters.get(line, 0)
            counters[line] = index + 1
            for key, value in zip(data, (text, confidence, 10 + index * 60, 20 + line * 30, 50, 12), strict=True):
                data[key].append(value)
        return data

    def image_to_osd(self, image: Image.Image, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("osd", {**kwargs, "size": image.size}))
        if isinstance(self.osd, Exception):
            raise self.osd
        return self.osd


def install_stub_tesseract(monkeypatch: pytest.MonkeyPatch) -> StubTesseract:
    """Replace the pytesseract module used by `app.worker.ocr` with a scripted stub (real exception classes)."""
    import pytesseract

    from app.worker import ocr

    stub = StubTesseract()
    stub.Output = pytesseract.Output
    stub.TesseractNotFoundError = pytesseract.TesseractNotFoundError
    stub.TesseractError = pytesseract.TesseractError
    stub.pytesseract = types.SimpleNamespace(tesseract_cmd="")
    monkeypatch.setattr(ocr, "pytesseract", stub)
    return stub


def write(tmp_path: Path, name: str, data: bytes) -> str:
    """Write bytes under tmp_path and return the path as a string (what `extract_document` takes)."""
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)

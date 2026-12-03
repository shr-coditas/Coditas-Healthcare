"""Builders and process helpers for the QA agent's M2 tests and limit measurements (SYNTHETIC data only).

Everything is generated at test time (nothing committed except this code): dense text PDFs, multi-page scans built from
the committed synthetic lab reports, and pages that print unique CANARY tokens so a leak anywhere can be found.
"""

import time
from collections.abc import Callable
from pathlib import Path

import psutil
import pymupdf
from PIL import Image

from tests.support import extraction_docs as docs

# Unique, fake, distinctive tokens printed on the pages. Words are long and capitalised so Tesseract reads them intact.
CANARY_NAME = "ZORBLAXINE QUINTELLO"
CANARY_MRN = "MRN 7734129"
CANARY_DOB = "DOB 1971-03-19"
CANARY_LINES = (
    f"Patient Name: {CANARY_NAME}",
    f"{CANARY_MRN}",
    f"{CANARY_DOB}",
    "Accession ACC-WIBBLEFRAX-5521",
)
# What may be searched for in the DB / logs / responses: the whole tokens and the distinctive single words.
CANARY_TOKENS = [
    "ZORBLAXINE",
    "QUINTELLO",
    "7734129",
    "1971-03-19",
    "WIBBLEFRAX",
    "ACC-WIBBLEFRAX-5521",
    CANARY_NAME,
]

TEST_NAMES = ("Hemoglobin", "Hematocrit", "Glucose", "Sodium", "Potassium", "Creatinine", "Chloride", "Calcium")


# ---------------------------------------------------------------- documents


def dense_text_pdf(pages: int, lines_per_page: int = 60, extra_lines: tuple[str, ...] = ()) -> bytes:
    """A text-layer PDF with `pages` pages of dense lab-result-like rows (about 4,000 characters per page)."""
    doc = pymupdf.open()
    for page_index in range(pages):
        page = doc.new_page()
        row = 0
        for line in extra_lines:
            page.insert_text((54, 54 + 12 * row), line, fontsize=10)
            row += 1
        while row < lines_per_page:
            name = TEST_NAMES[(row + page_index) % len(TEST_NAMES)]
            value, low, high = f"{10 + (row * 7) % 90}.{row % 10}", 5 + row % 7, 50 + row % 40
            text = f"{name:<14} {value}  mg/dL   {low}.0-{high}.5   Normal  p{page_index + 1}"
            page.insert_text((54, 54 + 12 * row), text, fontsize=9)
            row += 1
    return doc.tobytes()


def source_page_image(index: int, dpi: int) -> Image.Image:
    """The `index`-th synthetic report page (cycles over 3 layouts x 2 patients) rendered at `dpi`."""
    layout = docs.LAYOUTS[index % len(docs.LAYOUTS)]
    return docs.render_source(layout, dpi, page=1 + (index // len(docs.LAYOUTS)) % 2)


def jpeg_scan_pdf(images: list[Image.Image], dpi: int, quality: int = 70) -> bytes:
    """An image-only PDF whose pages are JPEG-compressed pictures, like a real scanner output.

    `docs.image_only_pdf` stores PNG pixels as flate data: about 24 MB for ONE 300 dpi page, which the 10 MB upload
    limit would reject. JPEG pages keep a 15-page 300 dpi scan near 1 MB per page.
    """
    doc = pymupdf.open()
    cache: dict[int, bytes] = {}
    for image in images:
        key = id(image)
        if key not in cache:
            cache[key] = docs.jpeg_bytes(image, quality)
        page = doc.new_page(width=image.width * 72 / dpi, height=image.height * 72 / dpi)
        page.insert_image(page.rect, stream=cache[key])
    return doc.tobytes(deflate=True)


def scanned_report_pdf(pages: int, dpi: int, quality: int = 70) -> bytes:
    """A JPEG image-only PDF of `pages` synthetic report pages scanned at `dpi` (6 distinct pages, cycled)."""
    distinct = [source_page_image(index, dpi) for index in range(min(pages, 6))]
    return jpeg_scan_pdf([distinct[index % len(distinct)] for index in range(pages)], dpi, quality)


def canary_text_pdf() -> bytes:
    """A PDF whose TEXT LAYER carries the canaries."""
    return dense_text_pdf(1, lines_per_page=20, extra_lines=CANARY_LINES)


def canary_image(dpi: int = 200) -> Image.Image:
    """A page IMAGE with the canaries printed large and black on white (so OCR reads them)."""
    pdf = pymupdf.open()
    page = pdf.new_page()
    for index, line in enumerate(CANARY_LINES):
        page.insert_text((72, 100 + 28 * index), line, fontsize=16)
    for index in range(12):
        page.insert_text(
            (72, 260 + 20 * index), f"{TEST_NAMES[index % 8]} {12 + index}.4 g/dL 10.0-16.0 Normal", fontsize=12
        )
    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def canary_scanned_pdf(dpi: int = 200) -> bytes:
    """An image-only PDF (no text layer) that prints the canaries: only OCR can read them."""
    return jpeg_scan_pdf([canary_image(dpi)], dpi, quality=85)


# ---------------------------------------------------------------- processes


def our_children() -> dict[int, str]:
    """pid -> process name of every descendant of THIS process (the test), so other processes are never counted."""
    found: dict[int, str] = {}
    for child in psutil.Process().children(recursive=True):
        try:
            found[child.pid] = child.name().lower()
        except psutil.Error:
            continue
    return found


def leftover_children(before: dict[int, str], grace_s: float = 2.0) -> dict[int, str]:
    """Descendants of this process that did not exist in `before` and are still alive after a short grace period."""
    end = time.monotonic() + grace_s
    while True:
        left = {}
        for pid, name in our_children().items():
            if pid in before:
                continue
            try:
                if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                    continue
            except psutil.Error:
                continue
            left[pid] = name
        if not left or time.monotonic() >= end:
            return left
        time.sleep(0.1)


def temp_snapshot(*roots: Path) -> set[Path]:
    """Every file below the given directories (used to see what a run leaves behind in a temp dir)."""
    found: set[Path] = set()
    for root in roots:
        if root.exists():
            found.update(path for path in root.rglob("*") if path.is_file())
    return found


def poll_until(condition: Callable[[], bool], seconds: float, step_s: float = 0.2) -> bool:
    """True as soon as `condition()` holds, False after `seconds`."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(step_s)
    return condition()

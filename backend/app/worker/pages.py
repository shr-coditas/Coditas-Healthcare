"""Page access inside the worker: the PDF text layer, bounded rendering, image decoding and cheap image facts.

No OCR here (that is `app.worker.ocr`, the only module that touches Tesseract, ADR-22). These functions take and return
text/pixels for the direct-call tests; `extract_document` strips the text before anything leaves the worker.
"""

import math
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from app.worker.layout import Word

MIN_RENDER_DPI = 100  # floor for the render dpi chosen from a scan's own resolution
LOW_DPI = 100  # below this effective resolution a page is flagged `low_resolution` (OCR still runs)
LETTER_LONG_SIDE_IN = 11.0  # an image of unknown physical size is assumed to be a page of at most this length
INK_CONTRAST = 40  # grey levels away from the background that count as "ink"
MIN_INK_PIXELS = 20
MIN_INK_FRACTION = 0.00005


# ---------------------------------------------------------------- PDF pages


def extract_text_layer(page: pymupdf.Page) -> list[Word]:
    """The words of the PDF text layer with their boxes (page points, top-left origin). Empty when there is none."""
    return [
        Word(text=text, left=left, top=top, right=right, bottom=bottom)
        for left, top, right, bottom, text, *_ in page.get_text("words")
        if text.strip()
    ]


def bounded_dpi(width_pt: float, height_pt: float, dpi: int, max_pixels: int) -> int:
    """The requested dpi, reduced (never raised) until the rendered page has at most `max_pixels` pixels."""
    scale = dpi / 72
    while dpi > 1 and math.ceil(width_pt * scale) * math.ceil(height_pt * scale) > max_pixels:
        dpi -= 1
        scale = dpi / 72
    return dpi


def render_page(page: pymupdf.Page, dpi: int, max_pixels: int) -> Image.Image:
    """Render a PDF page to an RGB image at `dpi`, lowered if needed so the image never exceeds `max_pixels`."""
    used = bounded_dpi(page.rect.width, page.rect.height, dpi, max_pixels)
    pixmap = page.get_pixmap(dpi=used, alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def estimate_source_dpi(page: pymupdf.Page) -> float | None:
    """Effective resolution of the largest image placed on the page (None when the page carries no image).

    The largest one decides: a scanned page is one big picture, while a small logo must not lower the estimate.
    """
    placed = [
        info
        for info in page.get_image_info()
        if info["bbox"][2] > info["bbox"][0] and info["bbox"][3] > info["bbox"][1] and info["width"] > 0
    ]
    if not placed:
        return None
    largest = max(placed, key=lambda info: (info["bbox"][2] - info["bbox"][0]) * (info["bbox"][3] - info["bbox"][1]))
    return float(largest["width"] / ((largest["bbox"][2] - largest["bbox"][0]) / 72))


def render_dpi_for(requested: int, source_dpi: float | None) -> int:
    """Do not render a scan at more than its own resolution (it only adds OCR time); never below `MIN_RENDER_DPI`."""
    if source_dpi is None:
        return requested
    return min(requested, max(MIN_RENDER_DPI, round(source_dpi)))


# ---------------------------------------------------------------- image files


def flatten_to_rgb(image: Image.Image) -> Image.Image:
    """RGB copy; transparency is placed on white (a transparent PNG would otherwise turn black)."""
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def shrink_to_pixels(image: Image.Image, max_pixels: int) -> Image.Image:
    """Downscale (keeping the aspect ratio) so the image has at most `max_pixels` pixels."""
    pixels = image.width * image.height
    if pixels <= max_pixels:
        return image
    factor = math.sqrt(max_pixels / pixels)
    return image.resize(
        (max(1, int(image.width * factor)), max(1, int(image.height * factor))), Image.Resampling.LANCZOS
    )


def load_image(path: str, max_pixels: int) -> Image.Image:
    """Decode the FIRST frame of an image file to RGB, honour the EXIF orientation, bound the pixel count."""
    with Image.open(Path(path)) as opened:
        opened.seek(0)
        upright = ImageOps.exif_transpose(opened)
        return shrink_to_pixels(flatten_to_rgb(upright), max_pixels)


def estimate_image_dpi(image: Image.Image) -> float:
    """Effective resolution of an image of unknown physical size, assuming its long side is a page's 11 inches."""
    return max(image.width, image.height) / LETTER_LONG_SIDE_IN


# ---------------------------------------------------------------- image facts


def is_blank(image: Image.Image) -> bool:
    """True when almost every pixel is the background grey: too little ink to hold a word. Cheap (one histogram)."""
    histogram = image.convert("L").histogram()
    background = max(range(256), key=lambda level: histogram[level])
    ink = sum(count for level, count in enumerate(histogram) if abs(level - background) > INK_CONTRAST)
    return ink < max(MIN_INK_PIXELS, MIN_INK_FRACTION * image.width * image.height)

"""Builders for synthetic good, damaged and hostile PDFs and images. Generated in memory; nothing is committed.

Every PDF contains only the sentence "Synthetic page N" and every image is a plain gradient or blank: no patient data.
Each damage builder reproduces one case from the probes recorded in specs/06 ("M1 intake rules").
"""

import io
import struct
import zlib

import pymupdf
from PIL import Image

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- PDFs


def pdf_bytes(pages: int = 1) -> bytes:
    """A valid text PDF (uncompressed, so damage builders can find content streams)."""
    doc = pymupdf.open()
    for number in range(pages):
        doc.new_page().insert_text((72, 72), f"Synthetic page {number + 1}")
    return doc.tobytes()


def truncated(data: bytes, fraction: float) -> bytes:
    """The first `fraction` of the file: a download that stopped early."""
    return data[: int(len(data) * fraction)]


def without_last_bytes(data: bytes, count: int) -> bytes:
    """The file with its last `count` bytes cut off (loses the trailer)."""
    return data[:-count]


def with_bad_startxref(data: bytes) -> bytes:
    """Point `startxref` at nonsense so MuPDF has to rebuild the cross-reference table."""
    index = data.rfind(b"startxref")
    return data[:index] + b"startxref\n999999\n%%EOF\n"


def without_pages_tree(data: bytes) -> bytes:
    """Rename `/Pages` so the document opens fine but has zero pages and no repair flag."""
    return data.replace(b"/Pages", b"/Pagez")


def with_corrupt_content_stream(data: bytes) -> bytes:
    """Overwrite the first text operator so the page content stream has a syntax error."""
    start = data.find(b"BT")
    damaged = bytearray(data)
    damaged[start : start + 12] = b"~" * 12
    return bytes(damaged)


def pdf_with_jpeg() -> bytes:
    """A PDF whose page carries an embedded JPEG image (the case where damage only shows on render)."""
    gradient = Image.new("RGB", (300, 300))
    pixels = gradient.load()
    for x in range(300):
        for y in range(300):
            pixels[x, y] = ((x * 7) % 256, (y * 5) % 256, ((x + y) * 3) % 256)
    buffer = io.BytesIO()
    gradient.save(buffer, "JPEG", quality=90)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Synthetic scan page")
    page.insert_image(pymupdf.Rect(72, 100, 372, 400), stream=buffer.getvalue())
    return doc.tobytes()


def with_corrupt_embedded_jpeg(data: bytes) -> bytes:
    """Flip bytes inside the embedded JPEG's data (leaves the PDF structure intact)."""
    image_object = data.find(b"/Image")
    start = data.find(b"stream", image_object) + len(b"stream") + 2
    damaged = bytearray(data)
    for index in range(start + 40, start + 240):
        damaged[index] ^= 0xFF
    return bytes(damaged)


def encrypted_pdf(user_password: str) -> bytes:
    """An AES-256 PDF. With an empty user password it opens without a password (owner-only protection)."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Synthetic page 1")
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw=user_password)


JAVASCRIPT_ACTION = "<< /S /JavaScript /JS (app.alert\\(1\\)) >>"


def pdf_with_openaction_javascript() -> bytes:
    """JavaScript run when the document opens, written inline in the catalog."""
    doc = pymupdf.open()
    doc.new_page()
    doc.xref_set_key(doc.pdf_catalog(), "OpenAction", JAVASCRIPT_ACTION)
    return doc.tobytes()


def pdf_with_javascript_in_object_stream() -> bytes:
    """JavaScript in an indirect object that is stored inside an object stream (not visible to a catalog-only scan)."""
    doc = pymupdf.open()
    doc.new_page()
    action = doc.get_new_xref()
    doc.update_object(action, JAVASCRIPT_ACTION)
    doc.xref_set_key(doc.pdf_catalog(), "OpenAction", f"{action} 0 R")
    return doc.tobytes(use_objstms=1)


def pdf_with_annotation_javascript() -> bytes:
    """JavaScript attached to an annotation's action, not to the document."""
    doc = pymupdf.open()
    annotation = doc.new_page().add_text_annot((100, 100), "note")
    doc.xref_set_key(annotation.xref, "A", JAVASCRIPT_ACTION)
    return doc.tobytes()


def pdf_with_embedded_file() -> bytes:
    """A file embedded in the document's EmbeddedFiles name tree."""
    doc = pymupdf.open()
    doc.new_page()
    doc.embfile_add("payload.txt", b"synthetic payload")
    return doc.tobytes()


def pdf_with_file_attachment_annotation() -> bytes:
    """A file attached through a file-attachment annotation on a page."""
    doc = pymupdf.open()
    doc.new_page().add_file_annot((100, 100), b"synthetic payload", "payload.txt")
    return doc.tobytes()


# ---------------------------------------------------------------- images


def png_chunk(tag: bytes, body: bytes) -> bytes:
    """One PNG chunk with a correct CRC."""
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)


def grey_png(width: int, height: int, data_rows: int | None = None, extra_chunks: tuple[bytes, ...] = ()) -> bytes:
    """A hand-built 8-bit grey PNG. `data_rows` below `height` writes fewer pixel rows than the header claims."""
    rows = height if data_rows is None else data_rows
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    pixels = b"".join(b"\x00" + b"\x00" * width for _ in range(rows))
    body = png_chunk(b"IHDR", header) + b"".join(extra_chunks)
    return PNG_SIGNATURE + body + png_chunk(b"IDAT", zlib.compress(pixels, 9)) + png_chunk(b"IEND", b"")


def real_png(width: int = 64, height: int = 48) -> bytes:
    """A small valid PNG made by Pillow."""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 220, 240)).save(buffer, "PNG")
    return buffer.getvalue()


def real_jpeg(width: int = 64, height: int = 48) -> bytes:
    """A small valid JPEG made by Pillow."""
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 220, 240)).save(buffer, "JPEG")
    return buffer.getvalue()


def noisy_jpeg(width: int = 256, height: int = 256) -> bytes:
    """A JPEG with real scan data (so cutting it mid-scan loses pixels)."""
    gradient = Image.effect_noise((width, height), 80).convert("RGB")
    buffer = io.BytesIO()
    gradient.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def animated_png(frames: int = 2) -> bytes:
    """A PNG with several frames (APNG)."""
    images = [Image.new("RGB", (16, 16), (index * 40, 0, 0)) for index in range(frames)]
    buffer = io.BytesIO()
    images[0].save(buffer, "PNG", save_all=True, append_images=images[1:])
    return buffer.getvalue()


def png_with_bad_crc(data: bytes) -> bytes:
    """Flip one bit in the last byte of the first IDAT chunk's CRC."""
    index = data.find(b"IDAT")
    length = struct.unpack(">I", data[index - 4 : index])[0]
    crc_position = index + 4 + length + 3
    damaged = bytearray(data)
    damaged[crc_position] ^= 0x01
    return bytes(damaged)


def compressed_text_chunk_bomb(inflated_bytes: int = 200_000_000) -> bytes:
    """A small PNG carrying a `zTXt` chunk that inflates to `inflated_bytes` (about 200 KB on disk)."""
    body = b"Comment\x00\x00" + zlib.compress(b"\x00" * inflated_bytes, 9)
    return grey_png(10, 10, extra_chunks=(png_chunk(b"zTXt", body),))

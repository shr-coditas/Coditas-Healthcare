"""M1-AC3 (images): the layered image-bomb handling of specs/06 "M1 intake rules" and corrupt-image detection."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageFile

from app.worker import intake
from app.worker.intake import check_file
from tests.support import documents

LIMIT = 25_000_000
LIMITS = {"max_pdf_pages": 15, "max_image_pixels": LIMIT}


def check(tmp_path: Path, data: bytes, file_type: str = "png", limits: dict[str, int] | None = None) -> dict[str, Any]:
    """Write the bytes to a file and run the validator on it."""
    path = tmp_path / "upload.bin"
    path.write_bytes(data)
    return check_file(str(path), file_type, limits or LIMITS)


def rejected(result: dict[str, Any]) -> tuple[str, str]:
    """(code, signal) of a rejection; fails the test if the file was accepted."""
    assert result["ok"] is False, f"expected a rejection, got {result}"
    return result["code"], result["signal"]


@pytest.mark.parametrize(
    ("data", "file_type"),
    [
        pytest.param(documents.real_png(), "png", id="png"),
        pytest.param(documents.real_jpeg(), "jpeg", id="jpeg"),
        pytest.param(documents.grey_png(5000, 5000), "png", id="exactly-25-megapixels"),
        pytest.param(documents.grey_png(10, 10, extra_chunks=()), "png", id="tiny"),
    ],
)
def test_m1_ac3_valid_images_accepted_with_one_page(tmp_path: Path, data: bytes, file_type: str) -> None:
    assert check(tmp_path, data, file_type) == {"ok": True, "page_count": 1}


def test_m1_ac3_just_over_25_megapixels_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, documents.grey_png(5001, 5000)))[0] == "image_too_large"


def test_m1_ac3_header_claiming_huge_dimensions_rejected_without_decoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 128-byte file that claims 50 000 x 50 000 pixels: rejected from the header; pixel data is never decoded."""

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("pixel data must not be decoded for an oversized image")

    monkeypatch.setattr(ImageFile.ImageFile, "load", forbidden)
    data = documents.grey_png(50_000, 50_000, data_rows=1)
    assert len(data) < 1_000
    assert rejected(check(tmp_path, data))[0] == "image_too_large"


@pytest.mark.parametrize(("width", "height"), [(5001, 5000), (7000, 7000), (50_000, 50_000)])
def test_m1_ac3_pillow_guard_alone_catches_oversized_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int, height: int
) -> None:
    """Layer 2: with our own header check disabled, Pillow's guard (warning turned into an error) still rejects.

    Pillow only warns between 1x and 2x its limit, so 5001 x 5000 would pass unnoticed without the tightened guard.
    """
    monkeypatch.setattr(intake, "check_header_pixels", lambda image, max_pixels: None)
    data = documents.grey_png(width, height, data_rows=1)
    assert rejected(check(tmp_path, data)) == ("image_too_large", "pillow_guard")


def test_m1_ac3_pillow_global_limit_is_restored_after_each_check(tmp_path: Path) -> None:
    before = Image.MAX_IMAGE_PIXELS
    check(tmp_path, documents.grey_png(5001, 5000))
    assert Image.MAX_IMAGE_PIXELS == before


def test_m1_ac3_compressed_metadata_bomb_rejected_and_bounded(tmp_path: Path) -> None:
    """A tiny PNG with a chunk that inflates to 200 MB: refused by Pillow's text-chunk limit, never inflated."""
    data = documents.compressed_text_chunk_bomb()
    assert len(data) < 1_000_000
    assert rejected(check(tmp_path, data))[0] == "corrupt_file"


def test_m1_ac3_pixel_data_larger_than_header_declares_is_accepted(tmp_path: Path) -> None:
    """Probe: the decoder reads the declared size and ignores the rest, so this is not a hole (documented)."""
    assert check(tmp_path, documents.grey_png(10, 10, data_rows=10))["ok"] is True


@pytest.mark.parametrize(
    ("data", "file_type", "signal"),
    [
        pytest.param(
            documents.truncated(documents.grey_png(2000, 2000), 0.6), "png", "verify_failed", id="truncated-png"
        ),
        pytest.param(documents.png_with_bad_crc(documents.real_png()), "png", "verify_failed", id="png-bad-crc"),
        pytest.param(documents.truncated(documents.noisy_jpeg(), 0.5), "jpeg", "decode_failed", id="jpeg-cut-mid-scan"),
        pytest.param(b"\xff\xd8\xff", "jpeg", "image_open_failed", id="three-byte-jpeg-stub"),
        pytest.param(documents.PNG_SIGNATURE + b"garbage", "png", "image_open_failed", id="png-signature-then-garbage"),
    ],
)
def test_m1_ac3_corrupt_or_truncated_images_rejected(tmp_path: Path, data: bytes, file_type: str, signal: str) -> None:
    assert rejected(check(tmp_path, data, file_type)) == ("corrupt_file", signal)


def test_m1_ac3_each_pillow_step_catches_what_the_others_miss() -> None:
    """Why the intake runs open, verify() AND load(): each alone has a gap (evidence for specs/06, layer 4)."""
    import io

    truncated_png = documents.truncated(documents.grey_png(2000, 2000), 0.6)
    bad_crc_png = documents.png_with_bad_crc(documents.real_png())
    cut_jpeg = documents.truncated(documents.noisy_jpeg(), 0.5)

    Image.open(io.BytesIO(truncated_png))  # open reads the header only: truncation goes unnoticed
    with pytest.raises(OSError):
        Image.open(io.BytesIO(truncated_png)).verify()  # verify catches truncation in a PNG
    Image.open(io.BytesIO(bad_crc_png)).load()  # load does NOT notice a bad PNG chunk checksum
    with pytest.raises(SyntaxError):
        Image.open(io.BytesIO(bad_crc_png)).verify()  # verify does
    Image.open(io.BytesIO(cut_jpeg)).verify()  # verify is a no-op for JPEG
    with pytest.raises(OSError):
        Image.open(io.BytesIO(cut_jpeg)).load()  # load is the only check that catches a cut JPEG


def test_m1_ac3_multi_frame_image_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, documents.animated_png(2))) == ("unsupported_type", "multi_frame")


def test_m1_ac3_png_bytes_declared_as_jpeg_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, documents.real_png(), "jpeg")) == ("unsupported_type", "format_mismatch")

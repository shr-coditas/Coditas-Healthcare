"""M1-AC2: the file type comes from the first bytes, never from the name or Content-Type."""

import pytest

from app.pipeline.intake import detect_file_type
from tests.support import documents


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        pytest.param(documents.pdf_bytes()[:16], "pdf", id="pdf"),
        pytest.param(documents.real_png()[:16], "png", id="png"),
        pytest.param(documents.real_jpeg()[:16], "jpeg", id="jpeg"),
        pytest.param(b"\xff\xd8\xff", "jpeg", id="three-byte-jpeg-stub"),
        pytest.param(b"MZ\x90\x00\x03\x00\x00\x00", None, id="windows-exe"),
        pytest.param(b"PK\x03\x04\x14\x00\x06\x00", None, id="docx-or-zip"),
        pytest.param(b"hello, this is plain text", None, id="plain-text"),
        pytest.param(b"GIF89a\x01\x00\x01\x00", None, id="gif"),
        pytest.param(b"", None, id="empty"),
        pytest.param(b"%PDF", None, id="truncated-signature"),
    ],
)
def test_m1_ac2_detection_table(head: bytes, expected: str | None) -> None:
    assert detect_file_type(head) == expected


@pytest.mark.parametrize(
    "prefix",
    [
        pytest.param(b" ", id="one-space"),
        pytest.param(b"\n", id="newline"),
        pytest.param(b"\xef\xbb\xbf", id="utf8-bom"),
        pytest.param(b"JUNK\n", id="junk-line"),
    ],
)
def test_m1_ac2_pdf_signature_must_be_at_byte_zero(prefix: bytes) -> None:
    """Deliberate compatibility restriction (06 "M1 intake rules"): other readers accept these, the MVP does not."""
    assert detect_file_type(prefix + documents.pdf_bytes()[:16]) is None

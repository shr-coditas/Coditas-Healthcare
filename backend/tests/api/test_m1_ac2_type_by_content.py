"""M1-AC2 at API level: the detected type wins over the client's file name and Content-Type."""

import pytest

from tests.support import documents
from tests.support.api_env import ApiEnv, assert_rejected, post_file

pytestmark = pytest.mark.db


def test_m1_ac2_png_bytes_named_pdf_is_png(api_env: ApiEnv) -> None:
    response = post_file(api_env.client, documents.real_png(), name="x.pdf", content_type="application/pdf")
    assert response.status_code == 202
    assert response.json()["file_type"] == "png"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 200, id="exe"),
        pytest.param(b"just some plain text, not a document\n" * 5, id="txt"),
        pytest.param(b"PK\x03\x04\x14\x00\x06\x00" + b"\x00" * 200, id="docx"),
    ],
)
def test_m1_ac2_renamed_files_rejected(api_env: ApiEnv, data: bytes) -> None:
    response = post_file(api_env.client, data, name="report.pdf", content_type="application/pdf")
    assert_rejected(api_env, response, 415, "unsupported_type")


@pytest.mark.parametrize(
    "prefix",
    [
        pytest.param(b" ", id="one-space"),
        pytest.param(b"\n", id="newline"),
        pytest.param(b"\xef\xbb\xbf", id="utf8-bom"),
        pytest.param(b"JUNK\n", id="junk-line"),
    ],
)
def test_m1_ac2_pdf_requires_byte_zero(api_env: ApiEnv, prefix: bytes) -> None:
    """The deliberate restriction of P9, asserted at the API: a valid PDF with anything before `%PDF-` is refused."""
    response = post_file(api_env.client, prefix + documents.pdf_bytes())
    assert_rejected(api_env, response, 415, "unsupported_type")

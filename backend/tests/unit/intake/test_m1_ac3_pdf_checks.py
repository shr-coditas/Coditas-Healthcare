"""M1-AC3 (PDFs): every damage signal of specs/06 "M1 intake rules" fires, and valid files are not over-rejected.

`check_file` is the function the isolated worker runs; calling it directly keeps these tests fast. The
through-the-worker path is covered in test_m1_intake_through_worker.py.
"""

from pathlib import Path
from typing import Any

import pytest

from app.worker.intake import check_file
from tests.support import documents

LIMITS = {"max_pdf_pages": 15, "max_image_pixels": 25_000_000}
SYNTHETIC_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic"


def check(tmp_path: Path, data: bytes, file_type: str = "pdf") -> dict[str, Any]:
    """Write the bytes to a file and run the validator on it."""
    path = tmp_path / "upload.bin"
    path.write_bytes(data)
    return check_file(str(path), file_type, LIMITS)


def rejected(result: dict[str, Any]) -> tuple[str, str]:
    """(code, signal) of a rejection; fails the test if the file was accepted."""
    assert result["ok"] is False, f"expected a rejection, got {result}"
    return result["code"], result["signal"]


GOOD = documents.pdf_bytes(3)
SCAN = documents.pdf_with_jpeg()


@pytest.mark.parametrize(
    ("data", "code", "signal"),
    [
        pytest.param(b"%PDF-1.7\n", "corrupt_file", "open_failed", id="header-only"),
        pytest.param(b"%PDF-1.7\n" + b"\x00garbage" * 200, "corrupt_file", "open_failed", id="garbage-after-header"),
        pytest.param(documents.truncated(GOOD, 0.6), "corrupt_file", "open_failed", id="cut-at-60-percent"),
        pytest.param(documents.truncated(GOOD, 0.3), "corrupt_file", "repaired", id="cut-at-30-percent"),
        pytest.param(documents.truncated(GOOD, 0.9), "corrupt_file", "repaired", id="cut-at-90-percent"),
        pytest.param(documents.without_last_bytes(GOOD, 32), "corrupt_file", "repaired", id="last-32-bytes-missing"),
        pytest.param(documents.with_bad_startxref(GOOD), "corrupt_file", "repaired", id="broken-startxref"),
        pytest.param(documents.without_pages_tree(GOOD), "corrupt_file", "no_pages", id="missing-pages-tree"),
        pytest.param(
            documents.with_corrupt_content_stream(GOOD), "corrupt_file", "mupdf_warning", id="corrupt-content-stream"
        ),
        pytest.param(
            documents.with_corrupt_embedded_jpeg(SCAN), "corrupt_file", "mupdf_warning", id="corrupt-jpeg-inside-pdf"
        ),
    ],
)
def test_m1_ac3_pdf_damage_signals(tmp_path: Path, data: bytes, code: str, signal: str) -> None:
    """One fixture per signal. The signal is asserted too, so a silent change after an upgrade is visible."""
    assert rejected(check(tmp_path, data)) == (code, signal)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(GOOD + b"\n\n\ntrailing-junk", id="trailing-junk-after-eof"),
        pytest.param(documents.pdf_bytes(1), id="one-page"),
        pytest.param(SCAN, id="page-with-embedded-jpeg"),
    ],
)
def test_m1_ac3_pdf_oddities_that_are_accepted(tmp_path: Path, data: bytes) -> None:
    assert check(tmp_path, data)["ok"] is True


@pytest.mark.parametrize("path", sorted(SYNTHETIC_DIR.glob("*.pdf")), ids=lambda path: path.stem)
def test_m1_ac3_strict_warning_rule_accepts_every_synthetic_document(path: Path) -> None:
    """The strict rule (any MuPDF warning rejects) must not reject our own valid documents."""
    assert check_file(str(path), "pdf", LIMITS)["ok"] is True


def test_m1_ac3_synthetic_documents_exist() -> None:
    assert len(list(SYNTHETIC_DIR.glob("*.pdf"))) >= 6


def test_m1_ac3_pdf_accepted_result_reports_page_count(tmp_path: Path) -> None:
    assert check(tmp_path, GOOD) == {"ok": True, "page_count": 3}


@pytest.mark.parametrize(("pages", "accepted"), [(15, True), (16, False)])
def test_m1_ac3_page_limit_boundary(tmp_path: Path, pages: int, accepted: bool) -> None:
    result = check(tmp_path, documents.pdf_bytes(pages))
    assert result["ok"] is accepted
    if not accepted:
        assert rejected(result) == ("too_many_pages", "page_limit")


@pytest.mark.parametrize(
    "user_password",
    [pytest.param("secret", id="user-password"), pytest.param("", id="owner-password-only")],
)
def test_m1_ac3_encrypted_pdf_rejected_as_encrypted_not_corrupt(tmp_path: Path, user_password: str) -> None:
    """Owner-only protection opens without a password and is invisible to is_encrypted/needs_pass (probe)."""
    assert rejected(check(tmp_path, documents.encrypted_pdf(user_password)))[0] == "encrypted_pdf"


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(documents.pdf_with_openaction_javascript(), id="openaction-javascript"),
        pytest.param(documents.pdf_with_javascript_in_object_stream(), id="javascript-in-object-stream"),
        pytest.param(documents.pdf_with_annotation_javascript(), id="annotation-javascript"),
        pytest.param(documents.pdf_with_embedded_file(), id="embedded-file"),
        pytest.param(documents.pdf_with_file_attachment_annotation(), id="file-attachment-annotation"),
    ],
)
def test_m1_ac3_pdf_active_content_rejected(tmp_path: Path, data: bytes) -> None:
    assert rejected(check(tmp_path, data))[0] == "pdf_active_content"


def test_m1_ac3_empty_file_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, b"")) == ("empty_file", "zero_bytes")


def test_m1_ac3_pdf_without_signature_at_byte_zero_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, b"\n" + GOOD)) == ("unsupported_type", "pdf_signature")


def test_m1_ac3_unknown_file_type_rejected(tmp_path: Path) -> None:
    assert rejected(check(tmp_path, GOOD, file_type="docx"))[0] == "unsupported_type"


def test_m1_ac3_rejection_carries_no_free_text(tmp_path: Path) -> None:
    """Only codes leave the validator: no exception text, no file content."""
    result = check(tmp_path, documents.truncated(GOOD, 0.6))
    assert set(result) == {"ok", "code", "signal"}
    assert "Synthetic" not in repr(result)

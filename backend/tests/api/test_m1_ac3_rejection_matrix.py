"""M1-AC3 at API level: every rejection has its typed code and status, and persists nothing but one audit row.

The validators themselves are covered in tests/unit/intake (fast, in-process); this matrix proves the same files
are refused the same way through the real route and the real isolated worker. Fixtures are built lazily.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from app.isolation import IsolatedResult
from app.pipeline import intake
from tests.support import documents
from tests.support.api_env import ApiEnv, assert_rejected, files_under, post_file, table_rows

pytestmark = pytest.mark.db

MIB = 1024 * 1024
SYNTHETIC_DIR = Path(__file__).resolve().parents[1] / "data" / "synthetic"
Builder = Callable[[], bytes]


def pdf_padded_to(size: int) -> bytes:
    """A PDF header followed by padding: the right size and the right first bytes, never opened (too big anyway)."""
    return b"%PDF-1.7\n" + b"\n" * (size - 9)


def png_padded_to(size: int) -> bytes:
    """A valid PNG with zero bytes after IEND (Pillow ignores them), so it is exactly `size` bytes."""
    data = documents.real_png()
    return data + b"\x00" * (size - len(data))


def png_of(width: int, height: int, rows: int | None = None) -> bytes:
    """A hand-built grey PNG whose header claims width x height."""
    return documents.grey_png(width, height, data_rows=rows)


REJECTIONS: list[tuple[str, Builder, int, str]] = [
    ("over-10-mib", lambda: pdf_padded_to(10 * MIB + 1), 413, "file_too_large"),
    ("empty", lambda: b"", 422, "empty_file"),
    ("16-pages", lambda: documents.pdf_bytes(16), 422, "too_many_pages"),
    ("image-over-25mp", lambda: png_of(5001, 5000, rows=1), 422, "image_too_large"),
    ("image-bomb-50000-square", lambda: png_of(50_000, 50_000, rows=1), 422, "image_too_large"),
    ("image-in-pillow-warn-band", lambda: png_of(6000, 5000, rows=1), 422, "image_too_large"),
    ("multi-frame-png", lambda: documents.animated_png(2), 415, "unsupported_type"),
    ("png-bad-crc", lambda: documents.png_with_bad_crc(documents.real_png(200, 200)), 422, "corrupt_file"),
    ("png-truncated", lambda: documents.truncated(documents.real_png(200, 200), 0.6), 422, "corrupt_file"),
    ("jpeg-truncated", lambda: documents.truncated(documents.noisy_jpeg(), 0.6), 422, "corrupt_file"),
    ("pdf-header-only", lambda: b"%PDF-1.7\n", 422, "corrupt_file"),
    ("pdf-cut-at-60", lambda: documents.truncated(documents.pdf_bytes(3), 0.6), 422, "corrupt_file"),
    ("pdf-repaired-cut-at-30", lambda: documents.truncated(documents.pdf_bytes(3), 0.3), 422, "corrupt_file"),
    ("pdf-broken-startxref", lambda: documents.with_bad_startxref(documents.pdf_bytes(3)), 422, "corrupt_file"),
    ("pdf-no-pages-tree", lambda: documents.without_pages_tree(documents.pdf_bytes(3)), 422, "corrupt_file"),
    ("pdf-corrupt-content", lambda: documents.with_corrupt_content_stream(documents.pdf_bytes(3)), 422, "corrupt_file"),
    (
        "pdf-corrupt-embedded-jpeg",
        lambda: documents.with_corrupt_embedded_jpeg(documents.pdf_with_jpeg()),
        422,
        "corrupt_file",
    ),
    ("pdf-encrypted-user-password", lambda: documents.encrypted_pdf("secret"), 422, "encrypted_pdf"),
    ("pdf-encrypted-empty-password", lambda: documents.encrypted_pdf(""), 422, "encrypted_pdf"),
    ("pdf-openaction-javascript", documents.pdf_with_openaction_javascript, 422, "pdf_active_content"),
    ("pdf-annotation-javascript", documents.pdf_with_annotation_javascript, 422, "pdf_active_content"),
    ("pdf-embedded-file", documents.pdf_with_embedded_file, 422, "pdf_active_content"),
    ("pdf-attachment-annotation", documents.pdf_with_file_attachment_annotation, 422, "pdf_active_content"),
]


@pytest.mark.parametrize(("build", "status", "code"), [pytest.param(b, s, c, id=i) for i, b, s, c in REJECTIONS])
def test_m1_ac3_rejection_matrix(api_env: ApiEnv, build: Builder, status: int, code: str) -> None:
    response = post_file(api_env.client, build())
    assert_rejected(api_env, response, status, code)


def test_m1_ac3_multipart_without_file_field_is_rejected(api_env: ApiEnv) -> None:
    response = api_env.client.post("/documents", data={"note": "no file here"}, files={"other": ("a.pdf", b"%PDF-1.7")})
    assert_rejected(api_env, response, 422, "empty_file")


def test_m1_ac3_request_that_is_not_multipart_is_rejected(api_env: ApiEnv) -> None:
    response = api_env.client.post(
        "/documents", content=documents.pdf_bytes(), headers={"content-type": "application/pdf"}
    )
    assert_rejected(api_env, response, 422, "empty_file")


ACCEPTED: list[tuple[str, Builder, str, int]] = [
    ("exactly-10-mib", lambda: png_padded_to(10 * MIB), "png", 1),
    ("exactly-15-pages", lambda: documents.pdf_bytes(15), "pdf", 15),
    ("exactly-25-mp", lambda: png_of(5000, 5000), "png", 1),
    ("trailing-junk-after-eof", lambda: documents.pdf_bytes(2) + b"\x00junk after the end\n" * 20, "pdf", 2),
    ("pdf-with-embedded-jpeg", documents.pdf_with_jpeg, "pdf", 1),
]


@pytest.mark.parametrize(("build", "file_type", "pages"), [pytest.param(b, t, p, id=i) for i, b, t, p in ACCEPTED])
def test_m1_ac3_boundaries_and_oddities_are_accepted(
    api_env: ApiEnv, build: Builder, file_type: str, pages: int
) -> None:
    response = post_file(api_env.client, build())
    assert response.status_code == 202
    assert (response.json()["file_type"], response.json()["page_count"]) == (file_type, pages)


@pytest.mark.parametrize("path", sorted(SYNTHETIC_DIR.glob("*.pdf")), ids=lambda path: path.stem)
def test_m1_ac3_strict_warning_rule_accepts_our_own_synthetic_pdfs(api_env: ApiEnv, path: Path) -> None:
    response = post_file(api_env.client, path.read_bytes(), name="synthetic.pdf")
    assert response.status_code == 202, response.text


@pytest.mark.parametrize(
    ("error_code", "worker_code"),
    [
        ("extraction_timeout", "extraction_timeout"),
        ("worker_crashed", "worker_crashed"),
        ("worker_memory_exceeded", "worker_memory_exceeded"),
        ("worker_isolation_unavailable", "worker_isolation_unavailable"),
    ],
)
def test_m1_ac3_worker_failure_is_503_and_audited_with_worker_code(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch, error_code: str, worker_code: str
) -> None:
    monkeypatch.setattr(intake, "run_isolated", lambda *a, **k: IsolatedResult(ok=False, error_code=error_code))
    response = post_file(api_env.client, documents.pdf_bytes())
    assert_rejected(api_env, response, 503, "intake_unavailable")
    [audit] = table_rows(api_env.engine, "audit_log")
    assert audit["detail"] == {"reason": "intake_unavailable", "worker_code": worker_code}


def test_m1_ac3_worker_protocol_garbage_is_503_not_acceptance(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intake, "run_isolated", lambda *a, **k: IsolatedResult(ok=True, value={"ok": "yes"}))
    response = post_file(api_env.client, documents.pdf_bytes())
    assert_rejected(api_env, response, 503, "intake_unavailable")
    assert files_under(api_env.settings.originals_dir) == []


def test_m1_atomicity_temp_file_cleaned_after_a_rejection_and_a_success(api_env: ApiEnv) -> None:
    assert post_file(api_env.client, b"MZ" + b"\x00" * 100).status_code == 415
    assert post_file(api_env.client, documents.pdf_bytes()).status_code == 202
    assert files_under(api_env.settings.upload_tmp_dir) == []

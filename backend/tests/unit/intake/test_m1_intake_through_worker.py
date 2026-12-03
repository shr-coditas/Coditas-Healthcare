"""The intake check run the way production runs it: in the isolated worker, with typed rejections and 503 mapping."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.isolation import IsolatedResult
from app.pipeline import intake
from app.pipeline.intake import IntakeInfo, IntakeLimits, IntakeRejected, check_in_worker
from tests.support import documents

pytestmark_windows = pytest.mark.skipif(sys.platform != "win32", reason="isolated worker is Windows-only as tested")
LIMITS = IntakeLimits(
    max_upload_bytes=10 * 1024 * 1024, max_pdf_pages=15, max_image_pixels=25_000_000, deadline_s=20.0, memory_cap_mb=512
)


def write(tmp_path: Path, data: bytes) -> Path:
    """Write the bytes to a temporary upload file."""
    path = tmp_path / "upload.bin"
    path.write_bytes(data)
    return path


@pytestmark_windows
def test_m1_worker_accepts_a_valid_pdf(tmp_path: Path) -> None:
    info = check_in_worker(write(tmp_path, documents.pdf_bytes(2)), "pdf", LIMITS)
    assert info == IntakeInfo(file_type="pdf", page_count=2)


@pytestmark_windows
@pytest.mark.parametrize(
    ("data", "file_type", "code", "status"),
    [
        pytest.param(documents.truncated(documents.pdf_bytes(3), 0.3), "pdf", "corrupt_file", 422, id="repaired-pdf"),
        pytest.param(documents.encrypted_pdf("x"), "pdf", "encrypted_pdf", 422, id="encrypted"),
        pytest.param(documents.pdf_with_openaction_javascript(), "pdf", "pdf_active_content", 422, id="javascript"),
        pytest.param(documents.grey_png(50_000, 50_000, data_rows=1), "png", "image_too_large", 422, id="image-bomb"),
        pytest.param(documents.animated_png(2), "png", "unsupported_type", 415, id="multi-frame"),
    ],
)
def test_m1_worker_rejections_are_typed_with_http_status(
    tmp_path: Path, data: bytes, file_type: str, code: str, status: int
) -> None:
    with pytest.raises(IntakeRejected) as caught:
        check_in_worker(write(tmp_path, data), file_type, LIMITS)
    assert (caught.value.code, caught.value.http_status) == (code, status)
    assert caught.value.cause is not None


@pytest.mark.parametrize(
    "failure_code",
    ["extraction_timeout", "worker_crashed", "worker_memory_exceeded", "worker_isolation_unavailable"],
)
def test_m1_worker_failure_is_503_intake_unavailable_with_the_worker_code_as_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_code: str
) -> None:
    monkeypatch.setattr(
        intake, "run_isolated", lambda *args, **kwargs: IsolatedResult(ok=False, error_code=failure_code)
    )
    with pytest.raises(IntakeRejected) as caught:
        check_in_worker(write(tmp_path, documents.pdf_bytes()), "pdf", LIMITS)
    assert (caught.value.code, caught.value.http_status, caught.value.cause) == (
        "intake_unavailable",
        503,
        failure_code,
    )


def test_m1_worker_malformed_worker_answer_is_503(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A worker that returns something other than the agreed shape is a protocol failure, never a pass."""
    monkeypatch.setattr(intake, "run_isolated", lambda *args, **kwargs: IsolatedResult(ok=True, value={"ok": "yes"}))
    with pytest.raises(IntakeRejected) as caught:
        check_in_worker(write(tmp_path, documents.pdf_bytes()), "pdf", LIMITS)
    assert (caught.value.code, caught.value.http_status) == ("intake_unavailable", 503)


@pytest.mark.parametrize(
    "answer", [{"ok": True}, {"ok": True, "page_count": 0}, {"ok": False, "code": "made_up"}, None, []]
)
def test_m1_worker_answers_that_do_not_prove_acceptance_are_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: object
) -> None:
    monkeypatch.setattr(intake, "run_isolated", lambda *args, **kwargs: IsolatedResult(ok=True, value=answer))
    with pytest.raises(IntakeRejected) as caught:
        check_in_worker(write(tmp_path, documents.pdf_bytes()), "pdf", LIMITS)
    assert caught.value.code == "intake_unavailable"


def test_m1_intake_check_is_serialised_by_a_lock() -> None:
    """One intake worker at a time, so parallel uploads cannot multiply memory (06 P4)."""
    assert not intake.INTAKE_LOCK.locked()


def test_m1_worker_intake_module_imports_no_database_or_http_client() -> None:
    """The code that runs inside the worker must not be able to reach a database or the network (M1-AC9)."""
    code = (
        "import sys, app.worker.intake;"
        "names = ('sqlalchemy', 'psycopg', 'httpx', 'requests', 'urllib3', 'groq', 'fastapi');"
        "print(','.join(m for m in names if m in sys.modules))"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == ""

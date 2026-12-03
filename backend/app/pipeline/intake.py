"""Intake stage, API side: sniff the type from the first bytes, run the open-test in the isolated worker (06 M1).

The API process does no parsing beyond the magic-byte sniff; everything else happens in `app.worker.intake`.
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.errors import AppError
from app.isolation import IsolatedResult, run_isolated

logger = logging.getLogger(__name__)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
PDF_SIGNATURE = b"%PDF-"
WORKER_TARGET = "app.worker.intake:check_file"
INTAKE_UNAVAILABLE = "intake_unavailable"
# One intake worker at a time, so parallel uploads cannot multiply memory (06 P4).
INTAKE_LOCK = threading.Lock()

# HTTP status per rejection code (06 "M1 intake rules").
REJECTION_HTTP_STATUS = {
    "file_too_large": 413,
    "unsupported_type": 415,
    "empty_file": 422,
    "too_many_pages": 422,
    "image_too_large": 422,
    "corrupt_file": 422,
    "encrypted_pdf": 422,
    "pdf_active_content": 422,
    INTAKE_UNAVAILABLE: 503,
}


class IntakeRejected(AppError):
    """An upload was refused. `code`/`http_status` go to the client; `cause` is internal (audit detail, never shown)."""

    def __init__(self, code: str, cause: str | None = None) -> None:
        super().__init__(code, REJECTION_HTTP_STATUS[code])
        self.cause = cause


@dataclass(frozen=True)
class IntakeLimits:
    """Intake limits, taken from `Settings` so they are configuration and not constants."""

    max_upload_bytes: int
    max_pdf_pages: int
    max_image_pixels: int
    deadline_s: float
    memory_cap_mb: int

    @classmethod
    def from_settings(cls, settings: Settings) -> "IntakeLimits":
        """Build the limits from application settings."""
        return cls(
            max_upload_bytes=settings.max_upload_bytes,
            max_pdf_pages=settings.max_pdf_pages,
            max_image_pixels=settings.max_image_pixels,
            deadline_s=settings.intake_deadline_s,
            memory_cap_mb=settings.intake_memory_cap_mb,
        )

    def worker_args(self) -> dict[str, int]:
        """The limits the worker needs, as plain JSON-able values."""
        return {"max_pdf_pages": self.max_pdf_pages, "max_image_pixels": self.max_image_pixels}


@dataclass(frozen=True)
class IntakeInfo:
    """What a file that passed intake looks like: its detected type and page count."""

    file_type: str
    page_count: int


def detect_file_type(head: bytes) -> str | None:
    """`pdf`, `png` or `jpeg` from the first bytes only; None if unsupported. A PDF must start at byte zero."""
    if head.startswith(PDF_SIGNATURE):
        return "pdf"
    if head.startswith(PNG_SIGNATURE):
        return "png"
    if head.startswith(JPEG_SIGNATURE):
        return "jpeg"
    return None


def worker_rejection(value: Any) -> IntakeRejected | None:
    """The rejection a worker answer stands for, or None if (and only if) it proves acceptance."""
    if not isinstance(value, dict):
        return IntakeRejected(INTAKE_UNAVAILABLE, "worker_protocol_error")
    if value.get("ok") is True and isinstance(value.get("page_count"), int) and value["page_count"] >= 1:
        return None
    code = value.get("code")
    if value.get("ok") is False and code in REJECTION_HTTP_STATUS and code != INTAKE_UNAVAILABLE:
        return IntakeRejected(code, str(value.get("signal")))
    return IntakeRejected(INTAKE_UNAVAILABLE, "worker_protocol_error")


def unavailable(result: IsolatedResult) -> IntakeRejected:
    """A worker failure (timeout, crash, memory, isolation) becomes 503, with the worker's code as the cause."""
    return IntakeRejected(INTAKE_UNAVAILABLE, result.error_code)


def check_in_worker(path: Path, file_type: str, limits: IntakeLimits) -> IntakeInfo:
    """Run the open-test in the isolated worker. Returns the file's info or raises `IntakeRejected`."""
    with INTAKE_LOCK:
        result = run_isolated(
            WORKER_TARGET,
            (str(path), file_type, limits.worker_args()),
            deadline_s=limits.deadline_s,
            memory_cap_mb=limits.memory_cap_mb,
        )
    if not result.ok:
        raise unavailable(result)
    rejection = worker_rejection(result.value)
    if rejection is not None:
        logger.info("intake rejected code=%s signal=%s", rejection.code, rejection.cause)
        raise rejection
    return IntakeInfo(file_type=file_type, page_count=result.value["page_count"])

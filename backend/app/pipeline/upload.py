"""Intake orchestration for one upload (specs/01 §3 step 2, ADR-06): receive, sniff, open-test, store, record.

Order matters for atomicity: the file is moved into `originals/` first and the DB rows second; if the rows fail the
file is removed again, so a failed insert leaves nothing behind. Rejections never create a document or a file.
"""

import logging
import os
import uuid
from collections.abc import AsyncIterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError
from app.core.utils import git_sha, new_label
from app.db.documents import DocumentView, NewDocument, add_document_with_run, get_document_view, record_rejection
from app.pipeline.intake import (
    INTAKE_UNAVAILABLE,
    IntakeInfo,
    IntakeLimits,
    IntakeRejected,
    check_in_worker,
    detect_file_type,
)
from app.pipeline.upload_stream import ReceivedUpload, receive_upload

logger = logging.getLogger(__name__)


def build_config_snapshot(limits: IntakeLimits) -> dict[str, Any]:
    """What this run was started with: the commit and the intake limits. Never any other setting (no secrets)."""
    return {"git_sha": git_sha(), "limits": asdict(limits)}


def sniff_type(received: ReceivedUpload) -> str:
    """The detected type from the first bytes, or an `unsupported_type` rejection."""
    file_type = detect_file_type(received.head)
    if file_type is None:
        raise IntakeRejected("unsupported_type", "magic_bytes")
    return file_type


def promote_original(temp_path: Path, originals_dir: Path) -> str:
    """Move the spooled file to `originals/<uuid>` (same volume, atomic); return the random storage key."""
    originals_dir.mkdir(parents=True, exist_ok=True)
    key = str(uuid.uuid4())
    os.replace(temp_path, originals_dir / key)
    return key


def store_records(
    session: Session, settings: Settings, received: ReceivedUpload, info: IntakeInfo, limits: IntakeLimits
) -> uuid.UUID:
    """Move the file into place and insert the rows; if the rows fail, remove the file and answer 500."""
    key = promote_original(received.path, settings.originals_dir)
    new = NewDocument(
        label=new_label(),
        file_type=info.file_type,
        size_bytes=received.size_bytes,
        sha256=received.sha256,
        page_count=info.page_count,
        storage_key=key,
        config_snapshot=build_config_snapshot(limits),
    )
    try:
        return add_document_with_run(session, new)
    except Exception as exc:
        session.rollback()
        (settings.originals_dir / key).unlink(missing_ok=True)
        logger.error("document insert failed", extra={"error_code": type(exc).__name__.lower()})
        raise AppError("internal_error", 500) from None


def ingest(session: Session, settings: Settings, received: ReceivedUpload) -> DocumentView:
    """Sniff, open-test in the isolated worker, store and record. Blocking: run it in a worker thread."""
    limits = IntakeLimits.from_settings(settings)
    try:
        file_type = sniff_type(received)
        info = check_in_worker(received.path, file_type, limits)
        document_id = store_records(session, settings, received, info, limits)
    finally:
        received.path.unlink(missing_ok=True)
    view = get_document_view(session, document_id)
    if view is None:
        raise AppError("internal_error", 500)
    logger.info("upload accepted", extra={"document_id": document_id, "count": info.page_count})
    return view


def rejection_detail(rejection: IntakeRejected) -> dict[str, str]:
    """Audit detail: the reason code; for 503 also the worker's code (specs/06). Codes only."""
    detail = {"reason": rejection.code}
    if rejection.code == INTAKE_UNAVAILABLE and rejection.cause:
        detail["worker_code"] = rejection.cause
    return detail


def audit_rejection(session: Session, rejection: IntakeRejected) -> None:
    """Write the single `document_rejected` row. Fail closed: if the audit row cannot be written, answer 500."""
    try:
        record_rejection(session, rejection_detail(rejection))
    except Exception as exc:
        session.rollback()
        logger.error("rejection audit failed", extra={"error_code": type(exc).__name__.lower()})
        raise AppError("internal_error", 500) from None
    logger.info("upload rejected", extra={"error_code": rejection.code, "status_code": rejection.http_status})


async def accept_upload(
    chunks: AsyncIterable[bytes], content_type: str | None, session: Session, settings: Settings
) -> DocumentView:
    """Handle one upload end to end. A rejection is audited (once) and re-raised for the error handler."""
    try:
        received = await receive_upload(chunks, content_type, settings.upload_tmp_dir, settings.max_upload_bytes)
        return await run_in_threadpool(ingest, session, settings, received)
    except IntakeRejected as rejection:
        await run_in_threadpool(audit_rejection, session, rejection)
        raise

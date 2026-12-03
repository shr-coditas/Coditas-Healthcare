"""Database access for documents, their runs and the audit log (plain functions over a sync session)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, aliased

from app.db.models import AuditLog, Document, ProcessingRun

ACTOR = "local-user"  # specs/03 `audit_log.actor`: single local user in the MVP (Q15)
DOCUMENT_TARGET = "document"


@dataclass(frozen=True)
class DocumentView:
    """A document as the API shows it. Deliberately has no `sha256` and no `storage_key`."""

    id: uuid.UUID
    label: str
    file_type: str
    size_bytes: int
    page_count: int
    created_at: datetime
    status: str | None
    error_code: str | None
    duplicate_of: uuid.UUID | None
    run_id: uuid.UUID | None
    current_stage: str | None


@dataclass(frozen=True)
class NewDocument:
    """Everything needed to record an accepted upload."""

    label: str
    file_type: str
    size_bytes: int
    sha256: str
    page_count: int
    storage_key: str
    config_snapshot: dict[str, Any]


def view_statement() -> Select[Any]:
    """Document + its latest run's id/status/stage/error + the earliest same-hash document (`duplicate_of`)."""
    latest_run = (
        select(
            ProcessingRun.document_id,
            ProcessingRun.id,
            ProcessingRun.status,
            ProcessingRun.current_stage,
            ProcessingRun.error_code,
        )
        .distinct(ProcessingRun.document_id)
        .order_by(ProcessingRun.document_id, ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
        .subquery()
    )
    twin = aliased(Document)
    earliest = (
        select(twin.id)
        .where(twin.sha256 == Document.sha256)
        .order_by(twin.created_at, twin.id)
        .limit(1)
        .scalar_subquery()
    )
    return select(
        Document, latest_run.c.status, latest_run.c.error_code, earliest, latest_run.c.id, latest_run.c.current_stage
    ).outerjoin(latest_run, latest_run.c.document_id == Document.id)


def to_view(row: Any) -> DocumentView:
    """Turn one `view_statement` row into a `DocumentView`; `duplicate_of` is None for the earliest copy itself."""
    document, status, error_code, earliest_id, run_id, current_stage = row
    return DocumentView(
        id=document.id,
        label=document.label,
        file_type=document.file_type,
        size_bytes=document.size_bytes,
        page_count=document.page_count,
        created_at=document.created_at,
        status=status,
        error_code=error_code,
        duplicate_of=None if earliest_id == document.id else earliest_id,
        run_id=run_id,
        current_stage=current_stage,
    )


def list_documents(session: Session) -> list[DocumentView]:
    """All documents, newest first."""
    rows = session.execute(view_statement().order_by(Document.created_at.desc(), Document.id.desc())).all()
    return [to_view(row) for row in rows]


def get_document_view(session: Session, document_id: uuid.UUID) -> DocumentView | None:
    """One document's view, or None if it does not exist."""
    row = session.execute(view_statement().where(Document.id == document_id)).first()
    return None if row is None else to_view(row)


def get_document(session: Session, document_id: uuid.UUID) -> Document | None:
    """The full row (including the storage key; internal use only)."""
    return session.get(Document, document_id)


def add_audit(
    session: Session, action: str, target_id: uuid.UUID | None = None, detail: dict[str, Any] | None = None
) -> None:
    """Add an audit row to the session (the caller commits). `detail` holds codes only, never PHI."""
    session.add(
        AuditLog(
            actor=ACTOR,
            action=action,
            target_type=None if target_id is None else DOCUMENT_TARGET,
            target_id=target_id,
            detail=detail or {},
        )
    )


def add_document_with_run(session: Session, new: NewDocument) -> uuid.UUID:
    """Insert document + queued run + `document_uploaded` audit row in ONE transaction; return the document id."""
    document = Document(
        label=new.label,
        file_type=new.file_type,
        size_bytes=new.size_bytes,
        sha256=new.sha256,
        page_count=new.page_count,
        storage_key=new.storage_key,
    )
    session.add(document)
    session.flush()
    session.add(ProcessingRun(document_id=document.id, status="queued", config_snapshot=new.config_snapshot))
    add_audit(session, "document_uploaded", document.id)
    session.commit()
    return document.id


def record_rejection(session: Session, detail: dict[str, Any]) -> None:
    """One `document_rejected` audit row (no target: nothing was stored), committed on its own."""
    add_audit(session, "document_rejected", None, detail)
    session.commit()

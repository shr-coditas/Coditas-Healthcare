"""Document routes: upload, list, detail and the audited original download (M1)."""

import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.utils import parse_uuid
from app.db.documents import DocumentView, add_audit, get_document, get_document_view, list_documents
from app.db.session import get_session
from app.pipeline.upload import accept_upload

logger = logging.getLogger(__name__)
router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

# Detected type -> (response content type, download extension). Never derived from anything the client sent.
DOWNLOAD_TYPES = {"pdf": ("application/pdf", "pdf"), "jpeg": ("image/jpeg", "jpg"), "png": ("image/png", "png")}


class DocumentOut(BaseModel):
    """One document. `sha256` and `storage_key` are deliberately not part of the API."""

    id: uuid.UUID
    label: str
    file_type: str
    size_bytes: int
    page_count: int
    created_at: datetime
    status: str | None
    error_code: str | None
    duplicate_of: uuid.UUID | None
    run_id: uuid.UUID | None  # the latest run (M2)
    current_stage: str | None  # the latest run's stage (M2)


class DocumentList(BaseModel):
    """`GET /documents` body."""

    items: list[DocumentOut]


def to_out(view: DocumentView) -> DocumentOut:
    """The API model for a view."""
    return DocumentOut.model_validate(view, from_attributes=True)


def require_view(session: Session, raw_id: str) -> DocumentView:
    """The document for a path id; a malformed or unknown id is the same 404."""
    document_id = parse_uuid(raw_id)
    view = None if document_id is None else get_document_view(session, document_id)
    if view is None:
        raise AppError("not_found", 404)
    return view


def require_original_file(session: Session, settings: Settings, document_id: uuid.UUID) -> Path:
    """The stored file's path; a document whose file is gone is a server fault (500), not a 404."""
    document = get_document(session, document_id)
    path = settings.originals_dir / document.storage_key if document else None
    if path is None or not path.is_file():
        logger.error("original missing on disk", extra={"document_id": document_id})
        raise AppError("internal_error", 500)
    return path


@router.post("/documents", status_code=202, response_model=DocumentOut)
async def upload_document(request: Request, session: SessionDep, settings: SettingsDep) -> DocumentOut:
    """Stream the body, validate by content, store the original and queue a run. See `app.pipeline.upload`."""
    view = await accept_upload(request.stream(), request.headers.get("content-type"), session, settings)
    return to_out(view)


@router.get("/documents", response_model=DocumentList)
def get_documents(session: SessionDep) -> DocumentList:
    """All documents, newest first."""
    return DocumentList(items=[to_out(view) for view in list_documents(session)])


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document_detail(document_id: str, session: SessionDep) -> DocumentOut:
    """One document, or 404."""
    return to_out(require_view(session, document_id))


@router.get("/documents/{document_id}/original")
def download_original(document_id: str, session: SessionDep, settings: SettingsDep) -> FileResponse:
    """The only way to read an original: audited (`original_accessed`), served as an attachment named by the label."""
    view = require_view(session, document_id)
    path = require_original_file(session, settings, view.id)
    add_audit(session, "original_accessed", view.id)
    session.commit()
    content_type, extension = DOWNLOAD_TYPES[view.file_type]
    return FileResponse(
        path,
        media_type=content_type,
        filename=f"{view.label}.{extension}",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )

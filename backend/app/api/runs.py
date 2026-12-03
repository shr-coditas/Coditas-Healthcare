"""Run routes (M2): a run's status/summary and its trace. No text and no storage details are ever returned."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.utils import parse_uuid
from app.db.models import ProcessingRun
from app.db.runs import get_run, list_run_events
from app.db.session import get_session
from app.pipeline.extraction_result import ExtractionSummary

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


class RunOut(BaseModel):
    """One run. `config_snapshot` is deliberately not part of the API."""

    id: uuid.UUID
    document_id: uuid.UUID
    status: str
    current_stage: str | None
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None
    extraction_summary: ExtractionSummary | None


class EventOut(BaseModel):
    """One trace row: the event fields only (codes, numbers and typed `detail`; no content by construction)."""

    seq: int
    parent_seq: int | None
    event_type: str
    name: str
    outcome: str
    error_code: str | None
    attempt: int
    duration_ms: int
    input_tokens: int | None
    output_tokens: int | None
    detail: dict[str, Any]
    created_at: datetime


def require_run(session: Session, raw_id: str) -> ProcessingRun:
    """The run for a path id; a malformed or unknown id is the same 404."""
    run_id = parse_uuid(raw_id)
    run = None if run_id is None else get_run(session, run_id)
    if run is None:
        raise AppError("not_found", 404)
    return run


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run_detail(run_id: str, session: SessionDep) -> RunOut:
    """One run with its extraction summary (metadata only), or 404."""
    return RunOut.model_validate(require_run(session, run_id), from_attributes=True)


@router.get("/runs/{run_id}/events", response_model=list[EventOut])
def get_run_events(run_id: str, session: SessionDep) -> list[EventOut]:
    """The run's trace as a flat list ordered by `seq`, or 404 for an unknown run."""
    run = require_run(session, run_id)
    return [EventOut.model_validate(event, from_attributes=True) for event in list_run_events(session, run.id)]

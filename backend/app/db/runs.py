"""Database access for processing runs and their trace: claim, finish, read (plain functions over a sync session)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import AgentEvent, Document, ProcessingRun

STAGE_TEXT_EXTRACTION = "text_extraction"
STAGE_DONE = "done"


@dataclass(frozen=True)
class ClaimedRun:
    """What the supervisor needs to start a worker: ids, the storage key and the detected type. Never any content."""

    run_id: uuid.UUID
    document_id: uuid.UUID
    storage_key: str
    file_type: str


def now() -> datetime:
    """The current time, timezone-aware (UTC)."""
    return datetime.now(UTC)


def lock_oldest_queued(session: Session) -> ProcessingRun | None:
    """The oldest `queued` run, row-locked; a run another transaction has locked is skipped, not waited for."""
    statement = (
        select(ProcessingRun)
        .where(ProcessingRun.status == "queued")
        .order_by(ProcessingRun.created_at, ProcessingRun.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return session.execute(statement).scalar_one_or_none()


def claim_next_run(session: Session, snapshot_additions: dict[str, Any]) -> ClaimedRun | None:
    """Claim the oldest queued run: running / text_extraction / started_at, plus config additions. Commits."""
    run = lock_oldest_queued(session)
    if run is None:
        session.rollback()
        return None
    document = session.get_one(Document, run.document_id)
    run.status = "running"
    run.current_stage = STAGE_TEXT_EXTRACTION
    run.started_at = now()
    run.config_snapshot = {**run.config_snapshot, **snapshot_additions}
    claimed = ClaimedRun(run.id, document.id, document.storage_key, document.file_type)
    session.commit()
    return claimed


def finish_run_ok(
    session: Session, run_id: uuid.UUID, summary: dict[str, Any], snapshot_additions: dict[str, Any]
) -> bool:
    """running -> completed/done with the summary. False if the run was not `running` (nothing changed). No commit."""
    run = session.execute(
        select(ProcessingRun).where(ProcessingRun.id == run_id, ProcessingRun.status == "running").with_for_update()
    ).scalar_one_or_none()
    if run is None:
        return False
    run.status = "completed"
    run.current_stage = STAGE_DONE
    run.extraction_summary = summary
    run.finished_at = now()
    run.config_snapshot = {**run.config_snapshot, **snapshot_additions}
    return True


def finish_run_failed(session: Session, run_id: uuid.UUID, error_code: str) -> bool:
    """running -> failed with a code, keeping `current_stage` (it names where the run failed). False if not running."""
    done = session.execute(
        update(ProcessingRun)
        .where(ProcessingRun.id == run_id, ProcessingRun.status == "running")
        .values(status="failed", error_code=error_code, finished_at=now())
    )
    return bool(done.rowcount)  # type: ignore[attr-defined]  # CursorResult for UPDATE; the stub says Result


def get_run(session: Session, run_id: uuid.UUID) -> ProcessingRun | None:
    """One run, or None."""
    return session.get(ProcessingRun, run_id)


def list_run_events(session: Session, run_id: uuid.UUID) -> list[AgentEvent]:
    """A run's trace rows, ordered by seq."""
    return list(
        session.execute(select(AgentEvent).where(AgentEvent.run_id == run_id).order_by(AgentEvent.seq)).scalars()
    )

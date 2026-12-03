"""The supervisor: claims queued runs and drives the isolated extraction worker (specs/01 §2.1, 06 M2, ADR-19).

One daemon thread, concurrency 1. Each tick it claims the oldest `queued` run, runs the worker through
`run_isolated`, validates the worker's answer and records the outcome plus one `text_extraction` stage event.
The supervisor never opens a document and never handles text: it only ever sees the worker's metadata answer.

The functions below are small and take plain arguments, so each can be tested without a thread. The thread itself
(`Supervisor`) only calls `process_next` in a loop and survives every exception.
"""

import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.runs import ClaimedRun, claim_next_run, finish_run_failed, finish_run_ok
from app.db.session import get_engine
from app.isolation import IsolatedResult, run_isolated
from app.pipeline.extraction_result import (
    EXTRACTION_ERROR_CODES,
    WORKER_PROTOCOL_ERROR,
    ExtractionFailure,
    ExtractionSuccess,
    parse_worker_answer,
    summary_of,
)
from app.pipeline.trace import TRACE_SCHEMA_VERSION, RunTrace, StageName, stage_event, write_event

logger = logging.getLogger(__name__)

FALLBACK_ERROR_CODE = "extraction_failed"
STOP_JOIN_TIMEOUT_S = 10.0
STAGE: StageName = "text_extraction"


@dataclass(frozen=True)
class StageOutcome:
    """The result of the extraction stage: a validated success, or the single error code that explains the failure."""

    success: ExtractionSuccess | None = None
    error_code: str | None = None


def pipeline_limits(settings: Settings) -> dict[str, Any]:
    """The extraction limits, as recorded in the run's `config_snapshot` (no secrets, no paths)."""
    return {
        "extraction_deadline_s": settings.extraction_deadline_s,
        "extraction_memory_cap_mb": settings.extraction_memory_cap_mb,
        "ocr_page_timeout_s": settings.ocr_page_timeout_s,
        "render_dpi": settings.render_dpi,
        "max_render_pixels": settings.max_render_pixels,
        "sparse_text_min_chars": settings.sparse_text_min_chars,
    }


def claim_snapshot_additions(settings: Settings) -> dict[str, Any]:
    """What a claimed run adds to its `config_snapshot`: the extraction limits and the trace schema version."""
    return {"extraction_limits": pipeline_limits(settings), "trace_schema_version": TRACE_SCHEMA_VERSION}


def worker_limits(settings: Settings) -> dict[str, Any]:
    """The limits the worker receives as its third argument (plain JSON values)."""
    return {
        "render_dpi": settings.render_dpi,
        "max_render_pixels": settings.max_render_pixels,
        "sparse_text_min_chars": settings.sparse_text_min_chars,
        "ocr_page_timeout_s": settings.ocr_page_timeout_s,
        "tesseract_cmd": settings.tesseract_cmd,
    }


def run_worker(claimed: ClaimedRun, settings: Settings) -> IsolatedResult:
    """Run the extraction function in the isolated worker. The path is built from the storage key only."""
    path = settings.originals_dir / claimed.storage_key
    return run_isolated(
        settings.worker_target,
        (str(path), claimed.file_type, worker_limits(settings)),
        deadline_s=settings.extraction_deadline_s,
        memory_cap_mb=settings.extraction_memory_cap_mb,
        extra_env={"OMP_THREAD_LIMIT": "1", "TESSERACT_CMD": settings.tesseract_cmd},
    )


def interpret_result(result: IsolatedResult) -> StageOutcome:
    """Map the isolation result to a stage outcome. Anything unexpected is `worker_protocol_error`, never a guess."""
    if not result.ok:
        known = result.error_code in EXTRACTION_ERROR_CODES
        return StageOutcome(error_code=result.error_code if known else WORKER_PROTOCOL_ERROR)
    answer = parse_worker_answer(result.value)
    if isinstance(answer, ExtractionSuccess):
        return StageOutcome(success=answer)
    if isinstance(answer, ExtractionFailure):
        return StageOutcome(error_code=answer.code)
    return StageOutcome(error_code=WORKER_PROTOCOL_ERROR)


def elapsed_ms(started: float) -> int:
    """Whole milliseconds since a `time.monotonic()` reading."""
    return int((time.monotonic() - started) * 1000)


def store_success(
    session: Session, trace: RunTrace, seq: int, run_id: uuid.UUID, success: ExtractionSuccess, duration_ms: int
) -> bool:
    """One transaction: run completed + summary + Tesseract version + the `ok` stage event. False if not running."""
    version = None if success.ocr is None else success.ocr.version
    additions = {"versions": {"tesseract": version}}
    if not finish_run_ok(session, run_id, summary_of(success), additions):
        session.rollback()
        return False
    write_event(session, stage_event(trace, seq, STAGE, duration_ms))
    session.commit()
    return True


def store_failure(
    session: Session, trace: RunTrace, seq: int, run_id: uuid.UUID, error_code: str, duration_ms: int
) -> bool:
    """One transaction: run failed with a code + the `error` stage event. False if the run was not running."""
    if not finish_run_failed(session, run_id, error_code):
        session.rollback()
        return False
    write_event(session, stage_event(trace, seq, STAGE, duration_ms, error_code))
    session.commit()
    return True


def record_outcome(
    session: Session, trace: RunTrace, seq: int, claimed: ClaimedRun, outcome: StageOutcome, duration_ms: int
) -> None:
    """Store the outcome (success or failure) and log the stage end."""
    if outcome.success is not None:
        if store_success(session, trace, seq, claimed.run_id, outcome.success, duration_ms):
            logger.info(
                "stage finished ok", extra={"run_id": claimed.run_id, "stage": STAGE, "duration_ms": duration_ms}
            )
        return
    code = outcome.error_code or FALLBACK_ERROR_CODE
    store_failure(session, trace, seq, claimed.run_id, code, duration_ms)
    logger.warning(
        "stage finished error",
        extra={"run_id": claimed.run_id, "stage": STAGE, "duration_ms": duration_ms, "error_code": code},
    )


def fail_after_error(
    session_factory: sessionmaker[Session], trace: RunTrace, seq: int, claimed: ClaimedRun, started: float
) -> None:
    """The supervisor itself failed after claiming: mark the run failed(extraction_failed). Never raises."""
    try:
        with session_factory() as session:
            store_failure(session, trace, seq, claimed.run_id, FALLBACK_ERROR_CODE, elapsed_ms(started))
    except Exception as exc:
        logger.error(
            "could not mark run failed", extra={"run_id": claimed.run_id, "error_code": type(exc).__name__.lower()}
        )


def execute_claimed(session_factory: sessionmaker[Session], settings: Settings, claimed: ClaimedRun) -> None:
    """The stage for one claimed run: reserve seq, run the worker, validate, store. Any exception ends in `failed`."""
    trace = RunTrace(claimed.run_id)
    seq = trace.reserve()
    started = time.monotonic()
    try:
        outcome = interpret_result(run_worker(claimed, settings))
        with session_factory() as session:
            record_outcome(session, trace, seq, claimed, outcome, elapsed_ms(started))
    except Exception as exc:
        logger.error(
            "run failed in supervisor", extra={"run_id": claimed.run_id, "error_code": type(exc).__name__.lower()}
        )
        fail_after_error(session_factory, trace, seq, claimed, started)


def process_next(session_factory: sessionmaker[Session], settings: Settings) -> bool:
    """Claim and process one queued run. True if a run was processed, False if the queue was empty."""
    with session_factory() as session:
        claimed = claim_next_run(session, claim_snapshot_additions(settings))
    if claimed is None:
        return False
    logger.info("run claimed", extra={"run_id": claimed.run_id, "document_id": claimed.document_id, "stage": STAGE})
    execute_claimed(session_factory, settings, claimed)
    return True


class Supervisor:
    """The daemon thread around `process_next`: started by the lifespan (never at import), stopped on shutdown."""

    def __init__(self, settings: Settings, session_factory: sessionmaker[Session]) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="extraction-supervisor", daemon=True)

    def start(self) -> None:
        """Start the thread."""
        self.thread.start()

    def is_running(self) -> bool:
        """Whether the thread is alive."""
        return self.thread.is_alive()

    def stop(self, timeout_s: float = STOP_JOIN_TIMEOUT_S) -> bool:
        """Ask the loop to stop and wait up to `timeout_s`. True if it stopped.

        A worker already running finishes (or is killed at its deadline) first, so this can time out; the thread is a
        daemon, so the process can still exit, and the interrupted run is left `running` for the M8 sweep.
        """
        self.stop_event.set()
        self.thread.join(timeout_s)
        return not self.thread.is_alive()

    def tick(self) -> bool:
        """One loop iteration. Never raises: an error is logged by type only and counts as 'nothing processed'."""
        try:
            return process_next(self.session_factory, self.settings)
        except Exception as exc:
            logger.error("supervisor tick failed", extra={"error_code": type(exc).__name__.lower()})
            return False

    def loop(self) -> None:
        """Process runs back to back; when idle (or after an error) wait one poll interval, waking early on stop."""
        logger.info("supervisor started")
        while not self.stop_event.is_set():
            if not self.tick():
                self.stop_event.wait(self.settings.supervisor_poll_interval_s)
        logger.info("supervisor stopped")


def start_supervisor(settings: Settings) -> Supervisor:
    """Create the supervisor on the application engine and start its thread."""
    supervisor = Supervisor(settings, sessionmaker(bind=get_engine()))
    supervisor.start()
    return supervisor

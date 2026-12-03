"""Helpers for the QA tests that run the REAL supervisor + REAL worker (+ real Tesseract) against `healthcare_test`."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.pipeline.supervisor import process_next
from tests.support import extraction_docs as docs
from tests.support.api_env import ApiEnv, QueuedRun, queue_run

REAL_TARGET = "app.worker.extract:extract_document"


def real_settings(env: ApiEnv, tesseract_cmd: str | None = None, **overrides: Any) -> Settings:
    """The env's settings with the REAL worker target, the real Tesseract (unless a path is given) and fast polling."""
    values: dict[str, Any] = {
        "worker_target": REAL_TARGET,
        "tesseract_cmd": (docs.TESSERACT or "") if tesseract_cmd is None else tesseract_cmd,
        "supervisor_poll_interval_s": 0.1,
        **overrides,
    }
    return env.settings.model_copy(update=values)


def process_real(env: ApiEnv, settings: Settings) -> bool:
    """One supervisor iteration (claim + REAL worker + store) against the test DB."""
    return process_next(sessionmaker(bind=env.engine), settings)


def queue_typed(env: ApiEnv, data: bytes, file_type: str = "pdf") -> QueuedRun:
    """Like `queue_run` (document + queued run, no upload) but with the document's `file_type` set (png, jpeg, pdf)."""
    queued = queue_run(env, data=data)
    if file_type != "pdf":
        with env.engine.begin() as connection:
            connection.execute(
                text("UPDATE documents SET file_type = :t WHERE id = :d"), {"t": file_type, "d": queued.document_id}
            )
    return queued

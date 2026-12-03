"""Helpers for supervisor tests: settings that point at a fake worker target, one-call processing, trace checks."""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.pipeline.supervisor import Supervisor, process_next
from tests.support.api_env import ApiEnv

FAKE = "tests.support.fake_extract_targets"
SHORT_DEADLINE_S = 3.0
SMALL_MEMORY_CAP_MB = 200


def settings_for(env: ApiEnv, target: str = "valid", **overrides: Any) -> Settings:
    """The env's settings with the worker pointed at `tests.support.fake_extract_targets:<target>` and short limits."""
    values = {
        "worker_target": f"{FAKE}:{target}",
        "extraction_deadline_s": 20.0,
        "extraction_memory_cap_mb": 512,
        "supervisor_poll_interval_s": 0.1,
        **overrides,
    }
    return env.settings.model_copy(update=values)


def factory_for(env: ApiEnv) -> "sessionmaker[Session]":
    """A session factory on the test engine."""
    return sessionmaker(bind=env.engine)


def process(env: ApiEnv, target: str = "valid", **overrides: Any) -> bool:
    """One supervisor iteration (claim + worker + store) against the test DB."""
    return process_next(factory_for(env), settings_for(env, target, **overrides))


def make_supervisor(env: ApiEnv, target: str = "valid", **overrides: Any) -> Supervisor:
    """A (not yet started) supervisor thread object on the test DB."""
    return Supervisor(settings_for(env, target, **overrides), factory_for(env))


def run_row(env: ApiEnv, run_id: uuid.UUID) -> dict[str, Any]:
    """One processing_runs row as a dict."""
    with env.engine.connect() as connection:
        return dict(
            connection.execute(text("SELECT * FROM processing_runs WHERE id = :i"), {"i": run_id}).one()._mapping
        )


def event_rows(env: ApiEnv, run_id: uuid.UUID) -> list[dict[str, Any]]:
    """A run's agent_events rows ordered by seq."""
    with env.engine.connect() as connection:
        rows = connection.execute(text("SELECT * FROM agent_events WHERE run_id = :i ORDER BY seq"), {"i": run_id})
        return [dict(row._mapping) for row in rows]


def assert_trace_invariants(events: list[dict[str, Any]], completed: bool = True) -> None:
    """OBS-AC1/AC2/AC7 on one run's rows: unique seq, gapless from 1 when `completed`, parents are lower stage seqs."""
    seqs = [event["seq"] for event in events]
    assert len(seqs) == len(set(seqs)), "seq must be unique per run"
    if completed:
        assert seqs == list(range(1, len(seqs) + 1)), "seq must be gapless on a run that ended normally"
    stage_seqs = {event["seq"] for event in events if event["event_type"] == "stage"}
    for event in events:
        if event["parent_seq"] is not None:
            assert event["parent_seq"] < event["seq"]
            assert event["parent_seq"] in stage_seqs or not completed
        if event["outcome"] in ("error", "rejected"):
            assert event["error_code"], "every error/rejected event carries a readable code"

"""M2: claiming a queued run is exclusive (FOR UPDATE SKIP LOCKED) and oldest-first; only `queued` runs are claimed."""

import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.runs import ClaimedRun, claim_next_run, lock_oldest_queued
from tests.support.api_env import ApiEnv, queue_run
from tests.support.supervisor_env import run_row

pytestmark = pytest.mark.db

T0 = datetime(2026, 1, 1, tzinfo=UTC)
ADDITIONS = {"extraction_limits": {"render_dpi": 300}}


def claim(env: ApiEnv) -> ClaimedRun | None:
    """One claim in its own session."""
    with sessionmaker(bind=env.engine)() as session:
        return claim_next_run(session, ADDITIONS)


def test_m2_claim_takes_the_oldest_first_and_then_runs_out(api_env: ApiEnv) -> None:
    newest = queue_run(api_env, created_at=T0 + timedelta(minutes=3))
    oldest = queue_run(api_env, created_at=T0)
    middle = queue_run(api_env, created_at=T0 + timedelta(minutes=1))
    claimed = [claim(api_env), claim(api_env), claim(api_env)]
    assert [c.run_id for c in claimed if c] == [oldest.run_id, middle.run_id, newest.run_id]
    assert claim(api_env) is None


def test_m2_claim_sets_running_stage_start_time_and_config_and_returns_only_ids_and_key(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    claimed = claim(api_env)
    assert claimed == ClaimedRun(queued.run_id, queued.document_id, queued.storage_key, "pdf")
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["current_stage"]) == ("running", "text_extraction")
    assert run["started_at"] is not None and run["finished_at"] is None
    assert run["config_snapshot"] == {"git_sha": "test", **ADDITIONS}


def test_m2_claim_ignores_runs_that_are_not_queued(api_env: ApiEnv) -> None:
    for status in ("running", "completed", "failed", "blocked"):
        queued = queue_run(api_env)
        with api_env.engine.begin() as connection:
            connection.execute(
                text("UPDATE processing_runs SET status = :s WHERE id = :i"), {"s": status, "i": queued.run_id}
            )
    assert claim(api_env) is None


def test_m2_claim_skips_a_run_another_transaction_has_locked(api_env: ApiEnv) -> None:
    """Session A holds the oldest run's row lock; session B must get the next run, not wait and not get the same one."""
    first = queue_run(api_env, created_at=T0)
    second = queue_run(api_env, created_at=T0 + timedelta(minutes=1))
    factory = sessionmaker(bind=api_env.engine)
    holder = factory()
    try:
        locked = lock_oldest_queued(holder)
        assert locked is not None and locked.id == first.run_id
        claimed = claim(api_env)
        assert claimed is not None and claimed.run_id == second.run_id
        assert claim(api_env) is None, "the only remaining queued run is locked by A: B skips it and finds nothing"
    finally:
        holder.rollback()
        holder.close()
    again = claim(api_env)
    assert again is not None and again.run_id == first.run_id


def test_m2_claim_is_exclusive_under_concurrency(api_env: ApiEnv) -> None:
    """Many threads race for fewer runs: every run is claimed by exactly one thread and the rest get nothing."""
    runs = {queue_run(api_env).run_id for _ in range(5)}
    thread_count = 12
    barrier = threading.Barrier(thread_count)
    results: list[ClaimedRun | None] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker() -> None:
        try:
            barrier.wait(10)
            outcome = claim(api_env)
            with lock:
                results.append(outcome)
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert errors == []
    claimed_ids = [c.run_id for c in results if c is not None]
    assert len(claimed_ids) == len(set(claimed_ids)), "no run was handed out twice"
    assert set(claimed_ids) == runs
    assert results.count(None) == thread_count - len(runs)

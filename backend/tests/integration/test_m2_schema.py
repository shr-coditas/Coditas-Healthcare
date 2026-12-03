"""M2 schema: migration 0003 (agent_events + processing_runs.extraction_summary) and the constraints in specs/03."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Connection, Engine, inspect, text

from tests.integration.test_m0_ac2_migrations import alembic_config, current_revision, head_revision
from tests.integration.test_m1_schema import assert_rejected, insert_document, insert_run

pytestmark = pytest.mark.db

REVISION_0002 = "0002_m1_intake"
REVISION_0003 = "0003_m2_extraction_trace"


def insert_event(conn: Connection, run_id: uuid.UUID, seq: int = 1, **overrides: Any) -> None:
    """Insert an agent_events row with valid defaults (a stage event); `overrides` replace columns."""
    values: dict[str, Any] = {
        "run_id": run_id,
        "seq": seq,
        "event_type": "stage",
        "name": "text_extraction",
        "outcome": "ok",
        "duration_ms": 10,
        **overrides,
    }
    if isinstance(values.get("detail"), dict):
        values["detail"] = json.dumps(values["detail"])
    columns = ", ".join(values)
    placeholders = ", ".join(f":{name}" for name in values)
    conn.execute(text(f"INSERT INTO agent_events ({columns}) VALUES ({placeholders})"), values)  # noqa: S608


@pytest.fixture
def conn(test_engine: Engine, test_db_url: str) -> Iterator[Connection]:
    """A connection on the migrated test DB; everything the test writes is rolled back."""
    command.upgrade(alembic_config(test_db_url), "head")
    with test_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def run_id(conn: Connection) -> uuid.UUID:
    """A run to hang events on."""
    return insert_run(conn, insert_document(conn))


@pytest.mark.db
def test_m2_migration_0003_up_down_up(test_engine: Engine, test_db_url: str) -> None:
    config = alembic_config(test_db_url)
    command.upgrade(config, "head")
    assert head_revision(config) == REVISION_0003
    assert "agent_events" in inspect(test_engine).get_table_names()
    command.downgrade(config, REVISION_0002)
    assert current_revision(test_engine) == REVISION_0002
    inspector = inspect(test_engine)
    assert "agent_events" not in inspector.get_table_names()
    assert "extraction_summary" not in {c["name"] for c in inspector.get_columns("processing_runs")}
    command.upgrade(config, "head")
    assert current_revision(test_engine) == REVISION_0003
    assert "extraction_summary" in {c["name"] for c in inspect(test_engine).get_columns("processing_runs")}


def test_m2_schema_table_columns_and_indexes(conn: Connection) -> None:
    inspector = inspect(conn)
    columns = {c["name"]: c for c in inspector.get_columns("agent_events")}
    assert set(columns) == {
        "id",
        "run_id",
        "seq",
        "parent_seq",
        "event_type",
        "name",
        "outcome",
        "error_code",
        "attempt",
        "duration_ms",
        "input_tokens",
        "output_tokens",
        "detail",
        "created_at",
    }
    assert str(columns["detail"]["type"]).upper() == "JSONB"
    unique = {tuple(u["column_names"]) for u in inspector.get_unique_constraints("agent_events")}
    assert ("run_id", "seq") in unique
    assert ("run_id", "event_type") in {tuple(i["column_names"]) for i in inspector.get_indexes("agent_events")}
    summary = {c["name"]: c for c in inspector.get_columns("processing_runs")}["extraction_summary"]
    assert summary["nullable"] is True
    assert str(summary["type"]).upper() == "JSONB"


def test_m2_schema_valid_event_gets_defaults(conn: Connection, run_id: uuid.UUID) -> None:
    insert_event(conn, run_id)
    row = conn.execute(text("SELECT attempt, detail, created_at, parent_seq FROM agent_events")).one()
    assert row.attempt == 1
    assert row.detail == {}
    assert row.created_at is not None
    assert row.parent_seq is None


def test_m2_schema_seq_is_unique_per_run_only(conn: Connection, run_id: uuid.UUID) -> None:
    insert_event(conn, run_id, seq=1)
    assert_rejected(conn, lambda: insert_event(conn, run_id, seq=1))
    other_run = insert_run(conn, insert_document(conn))
    insert_event(conn, other_run, seq=1)


@pytest.mark.parametrize("seq", [0, -1])
def test_m2_schema_seq_starts_at_one(conn: Connection, run_id: uuid.UUID, seq: int) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, seq=seq))


@pytest.mark.parametrize(
    ("seq", "parent_seq", "allowed"), [(2, 1, True), (2, 2, False), (2, 3, False), (1, None, True)]
)
def test_m2_schema_parent_seq_must_be_lower(
    conn: Connection,
    run_id: uuid.UUID,
    seq: int,
    parent_seq: int | None,
    allowed: bool,
) -> None:
    if allowed:
        insert_event(conn, run_id, seq=seq, parent_seq=parent_seq, event_type="tool_call")
    else:
        assert_rejected(conn, lambda: insert_event(conn, run_id, seq=seq, parent_seq=parent_seq))


@pytest.mark.parametrize(
    "event_type", ["stage", "llm_call", "tool_call", "validation", "guardrail", "budget_exceeded", "error"]
)
def test_m2_schema_event_types_allowed(conn: Connection, run_id: uuid.UUID, event_type: str) -> None:
    insert_event(conn, run_id, event_type=event_type)


@pytest.mark.parametrize("event_type", ["stage_started", "log", ""])
def test_m2_schema_event_type_rejects_unknown(conn: Connection, run_id: uuid.UUID, event_type: str) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, event_type=event_type))


@pytest.mark.parametrize("outcome", ["ok", "skipped", "warned"])
def test_m2_schema_outcome_allowed_without_code(conn: Connection, run_id: uuid.UUID, outcome: str) -> None:
    insert_event(conn, run_id, outcome=outcome)


@pytest.mark.parametrize("outcome", ["done", "failed", ""])
def test_m2_schema_outcome_rejects_unknown(conn: Connection, run_id: uuid.UUID, outcome: str) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, outcome=outcome))


@pytest.mark.parametrize("outcome", ["error", "rejected"])
def test_m2_schema_error_and_rejected_require_a_code(conn: Connection, run_id: uuid.UUID, outcome: str) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, outcome=outcome))
    insert_event(conn, run_id, seq=2, outcome=outcome, error_code="extraction_timeout")


def test_m2_schema_attempt_and_duration_bounds(conn: Connection, run_id: uuid.UUID) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, attempt=0))
    assert_rejected(conn, lambda: insert_event(conn, run_id, duration_ms=-1))
    insert_event(conn, run_id, attempt=2, duration_ms=0)


def test_m2_schema_tokens_only_on_llm_calls_and_never_negative(conn: Connection, run_id: uuid.UUID) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, input_tokens=5))
    assert_rejected(conn, lambda: insert_event(conn, run_id, event_type="tool_call", output_tokens=5))
    assert_rejected(conn, lambda: insert_event(conn, run_id, event_type="llm_call", input_tokens=-1))
    insert_event(conn, run_id, event_type="llm_call", input_tokens=100, output_tokens=20)


@pytest.mark.parametrize("detail", ["[]", '"text"', "1", "null"])
def test_m2_schema_detail_must_be_an_object(conn: Connection, run_id: uuid.UUID, detail: str) -> None:
    assert_rejected(conn, lambda: insert_event(conn, run_id, detail=detail))


def test_m2_schema_event_requires_an_existing_run(conn: Connection) -> None:
    assert_rejected(conn, lambda: insert_event(conn, uuid.uuid4()))


def test_m2_schema_run_with_events_cannot_be_deleted(conn: Connection, run_id: uuid.UUID) -> None:
    """ON DELETE RESTRICT: nothing silently vanishes (03 §1)."""
    insert_event(conn, run_id)
    assert_rejected(conn, lambda: conn.execute(text("DELETE FROM processing_runs WHERE id = :i"), {"i": run_id}))


def test_m2_schema_extraction_summary_defaults_to_null(conn: Connection, run_id: uuid.UUID) -> None:
    assert (
        conn.execute(text("SELECT extraction_summary FROM processing_runs WHERE id = :i"), {"i": run_id}).scalar()
        is None
    )

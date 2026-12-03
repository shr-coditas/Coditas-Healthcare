"""M1 schema: migration 0002 (documents, processing_runs, audit_log) and the constraints promised by specs/03."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_m0_ac2_migrations import alembic_config

pytestmark = pytest.mark.db

DOCUMENT_DEFAULTS: dict[str, Any] = {
    "label": "doc-ab12cd",
    "file_type": "pdf",
    "size_bytes": 1234,
    "sha256": "a" * 64,
    "page_count": 1,
}


@pytest.fixture
def conn(test_engine: Engine, test_db_url: str) -> Iterator[Connection]:
    """A connection on the migrated test DB; everything the test writes is rolled back."""
    command.upgrade(alembic_config(test_db_url), "head")
    with test_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def insert_document(conn: Connection, **overrides: Any) -> uuid.UUID:
    """Insert a documents row with valid defaults; return its id."""
    values = {**DOCUMENT_DEFAULTS, "storage_key": str(uuid.uuid4()), **overrides}
    columns = ", ".join(values)
    placeholders = ", ".join(f":{name}" for name in values)
    sql = f"INSERT INTO documents ({columns}) VALUES ({placeholders}) RETURNING id"
    return conn.execute(text(sql), values).scalar_one()


def insert_run(conn: Connection, document_id: uuid.UUID, status: str = "queued") -> uuid.UUID:
    """Insert a processing_runs row; return its id."""
    sql = "INSERT INTO processing_runs (document_id, status, config_snapshot) VALUES (:d, :s, '{}') RETURNING id"
    return conn.execute(text(sql), {"d": document_id, "s": status}).scalar_one()


def insert_audit(conn: Connection, action: str) -> None:
    """Insert an audit_log row with the given action."""
    conn.execute(text("INSERT INTO audit_log (actor, action) VALUES ('local-user', :a)"), {"a": action})


def assert_rejected(conn: Connection, statement: Any) -> None:
    """The statement must violate a constraint; a savepoint keeps the connection usable afterwards."""
    with pytest.raises(DBAPIError):  # IntegrityError for CHECK/FK/unique, DataError for an over-long value
        with conn.begin_nested():
            statement()


def test_m1_schema_tables_and_indexes_exist(conn: Connection) -> None:
    inspector = inspect(conn)
    assert {"documents", "processing_runs", "audit_log"} <= set(inspector.get_table_names())
    document_indexes = {tuple(i["column_names"]) for i in inspector.get_indexes("documents")}
    assert ("sha256",) in document_indexes
    run_indexes = {tuple(i["column_names"]) for i in inspector.get_indexes("processing_runs")}
    assert ("status",) in run_indexes
    assert ("document_id", "created_at") in run_indexes


def test_m1_schema_valid_rows_get_defaults(conn: Connection) -> None:
    document_id = insert_document(conn)
    run_id = insert_run(conn, document_id)
    created = conn.execute(text("SELECT created_at FROM documents WHERE id = :i"), {"i": document_id}).scalar_one()
    status = conn.execute(text("SELECT status FROM processing_runs WHERE id = :i"), {"i": run_id}).scalar_one()
    assert created is not None
    assert status == "queued"


@pytest.mark.parametrize("file_type", ["pdf", "jpeg", "png"])
def test_m1_schema_file_type_allowed(conn: Connection, file_type: str) -> None:
    insert_document(conn, file_type=file_type)


@pytest.mark.parametrize("file_type", ["jpg", "gif", "docx", ""])
def test_m1_schema_file_type_rejects_unknown(conn: Connection, file_type: str) -> None:
    assert_rejected(conn, lambda: insert_document(conn, file_type=file_type))


@pytest.mark.parametrize(("column", "value"), [("size_bytes", 0), ("size_bytes", -1), ("page_count", 0)])
def test_m1_schema_positive_numbers_enforced(conn: Connection, column: str, value: int) -> None:
    assert_rejected(conn, lambda: insert_document(conn, **{column: value}))


@pytest.mark.parametrize("sha256", ["a" * 63, "a" * 65, "", "A" * 64, "g" * 64])
def test_m1_schema_sha256_must_be_64_lowercase_hex(conn: Connection, sha256: str) -> None:
    """char(64) alone pads short values with spaces, which would silently break duplicate detection."""
    assert_rejected(conn, lambda: insert_document(conn, sha256=sha256))


def test_m1_schema_storage_key_is_unique(conn: Connection) -> None:
    insert_document(conn, storage_key="same-key")
    assert_rejected(conn, lambda: insert_document(conn, storage_key="same-key"))


def test_m1_schema_sha256_is_not_unique(conn: Connection) -> None:
    """Duplicate content is accepted with a hint (Q12), so the hash must not be unique."""
    insert_document(conn)
    insert_document(conn)


@pytest.mark.parametrize("status", ["queued", "running", "completed", "failed", "blocked"])
def test_m1_schema_run_status_allowed(conn: Connection, status: str) -> None:
    insert_run(conn, insert_document(conn), status)


@pytest.mark.parametrize("status", ["awaiting_review", "done", ""])
def test_m1_schema_run_status_rejects_unknown(conn: Connection, status: str) -> None:
    document_id = insert_document(conn)
    assert_rejected(conn, lambda: insert_run(conn, document_id, status))


def test_m1_schema_run_requires_an_existing_document(conn: Connection) -> None:
    assert_rejected(conn, lambda: insert_run(conn, uuid.uuid4()))


def test_m1_schema_document_with_runs_cannot_be_deleted(conn: Connection) -> None:
    """ON DELETE RESTRICT: nothing silently vanishes (03 §1)."""
    document_id = insert_document(conn)
    insert_run(conn, document_id)
    assert_rejected(conn, lambda: conn.execute(text("DELETE FROM documents WHERE id = :i"), {"i": document_id}))


@pytest.mark.parametrize(
    "action",
    [
        "document_uploaded",
        "document_rejected",
        "run_started",
        "redacted_text_viewed",
        "original_accessed",
        "result_viewed",
        "review_submitted",
        "run_reprocessed",
    ],
)
def test_m1_schema_audit_action_allowed(conn: Connection, action: str) -> None:
    insert_audit(conn, action)


def test_m1_schema_audit_action_rejects_unknown(conn: Connection) -> None:
    assert_rejected(conn, lambda: insert_audit(conn, "file_deleted"))


def test_m1_schema_audit_defaults_and_null_target(conn: Connection) -> None:
    insert_audit(conn, "document_rejected")
    row = conn.execute(text("SELECT target_type, target_id, detail FROM audit_log")).one()
    assert row.target_type is None
    assert row.target_id is None
    assert row.detail == {}

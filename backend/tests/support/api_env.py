"""Helpers for API tests: upload a synthetic file, read back what was persisted, look for planted canaries."""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings

TABLES = ("documents", "processing_runs", "audit_log")


@dataclass
class ApiEnv:
    """A TestClient wired to the test database and a throw-away storage directory."""

    client: TestClient
    engine: Engine
    settings: Settings


def empty_m1_tables(engine: Engine) -> None:
    """Delete all rows of the M1 tables (test database only)."""
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE audit_log, processing_runs, documents RESTART IDENTITY CASCADE"))


def post_file(
    client: TestClient, data: bytes, name: str = "report.pdf", content_type: str = "application/pdf"
) -> httpx.Response:
    """POST /documents with one multipart `file` part. The name and content type are the client's claims."""
    return client.post("/documents", files={"file": (name, data, content_type)})


def table_rows(engine: Engine, table: str) -> list[dict[str, Any]]:
    """Every row of a table as a dict (oldest first)."""
    with engine.connect() as connection:
        result = connection.execute(text(f"SELECT * FROM {table} ORDER BY created_at, id"))  # noqa: S608 - fixed names
        return [dict(row._mapping) for row in result]


def audit_actions(engine: Engine) -> list[str]:
    """The `action` of every audit row, oldest first."""
    return [row["action"] for row in table_rows(engine, "audit_log")]


def files_under(directory: Path) -> list[Path]:
    """Every file below `directory` (empty if it does not exist)."""
    return sorted(path for path in directory.rglob("*") if path.is_file()) if directory.exists() else []


def database_dump(engine: Engine) -> str:
    """All rows of all M1 tables as one text blob."""
    return "\n".join(str(row) for table in TABLES for row in table_rows(engine, table))


def storage_listing(settings: Settings) -> str:
    """Every path under the storage directory (names only), as one text blob."""
    root = settings.storage_dir
    return "\n".join(str(path.relative_to(root)) for path in sorted(root.rglob("*"))) if root.exists() else ""


def log_text(records: list[logging.LogRecord]) -> str:
    """Messages AND extra fields of captured log records."""
    return "\n".join(f"{record.getMessage()} {record.__dict__}" for record in records)


def response_text(response: httpx.Response) -> str:
    """Status, headers and body of a response as one text blob."""
    return f"{response.status_code} {dict(response.headers)} {response.text}"


def assert_no_canaries(canaries: list[str], **surfaces: str) -> None:
    """None of the planted strings may appear on any named surface (DB dump, logs, responses, storage paths)."""
    for name, blob in surfaces.items():
        for canary in canaries:
            assert canary not in blob, f"canary leaked into {name}"


def assert_rejected(env: ApiEnv, response: httpx.Response, status: int, code: str) -> None:
    """The M1-AC3 invariants: typed answer, nothing persisted, no file or temp file, exactly one audit row."""
    assert response.status_code == status
    assert response.json() == {"error": code}
    assert table_rows(env.engine, "documents") == []
    assert table_rows(env.engine, "processing_runs") == []
    assert files_under(env.settings.originals_dir) == []
    assert files_under(env.settings.upload_tmp_dir) == []
    [audit] = table_rows(env.engine, "audit_log")
    assert audit["action"] == "document_rejected"
    assert (audit["target_type"], audit["target_id"]) == (None, None)
    assert audit["detail"]["reason"] == code

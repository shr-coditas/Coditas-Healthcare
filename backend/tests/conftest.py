"""Shared fixtures. Database tests are marked `db` and skip with a clear reason when Postgres is not reachable."""

from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.core.config import get_settings
from app.db.session import build_engine, database_is_reachable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_SKIP_REASON = "PostgreSQL test DB not reachable: start Docker Desktop, then `docker compose up -d postgres`"


@pytest.fixture(scope="session")
def test_db_url() -> str:
    """URL of the separate `healthcare_test` database."""
    return get_settings().test_database_url


@pytest.fixture(scope="session")
def test_engine(test_db_url: str) -> Engine:
    """Engine for the test database; skips the test if it cannot be reached."""
    engine = build_engine(test_db_url, connect_timeout_s=3)
    if not database_is_reachable(engine):
        pytest.skip(DB_SKIP_REASON)
    return engine

"""Shared fixtures. Database tests are marked `db` and skip with a clear reason when Postgres is not reachable."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import build_engine, database_is_reachable, get_session
from app.main import app
from tests.integration.test_m0_ac2_migrations import alembic_config
from tests.support.api_env import ApiEnv, empty_m1_tables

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


@pytest.fixture
def api_env(test_engine: Engine, test_db_url: str, tmp_path: Path) -> Iterator[ApiEnv]:
    """The real app on a migrated, emptied `healthcare_test` DB, storing files under `tmp_path`."""
    assert test_engine.url.database is not None and test_engine.url.database.endswith("_test")
    command.upgrade(alembic_config(test_db_url), "head")
    empty_m1_tables(test_engine)
    settings = Settings(storage_dir=tmp_path / "storage")
    factory = sessionmaker(bind=test_engine)

    def session_for_test() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = session_for_test
    app.dependency_overrides[get_settings] = lambda: settings
    yield ApiEnv(TestClient(app), test_engine, settings)
    app.dependency_overrides.clear()
    empty_m1_tables(test_engine)  # other tests (test_m1_schema) assume the tables start empty

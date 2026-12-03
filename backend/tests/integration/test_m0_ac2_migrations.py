"""M0-AC2: alembic upgrade head -> downgrade base -> upgrade head succeed on the test database."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    """Alembic config pointing at the test database."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "app" / "db" / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    return config


def current_revision(engine: Engine) -> str | None:
    """Revision recorded in alembic_version, or None if the table is empty."""
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()


def head_revision(config: Config) -> str | None:
    """Newest revision in the migration scripts, so this test does not need editing every milestone."""
    return ScriptDirectory.from_config(config).get_current_head()


@pytest.mark.db
def test_m0_ac2_upgrade_downgrade_upgrade(test_engine: Engine, test_db_url: str) -> None:
    config = alembic_config(test_db_url)
    command.upgrade(config, "head")
    assert current_revision(test_engine) == head_revision(config)
    command.downgrade(config, "base")
    assert current_revision(test_engine) is None
    command.upgrade(config, "head")
    assert current_revision(test_engine) == head_revision(config)

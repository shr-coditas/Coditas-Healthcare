"""Alembic environment. Online mode only; the URL comes from the caller or from application settings."""

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings

TARGET_METADATA = None  # tables arrive per milestone (specs/03); M0 is the empty baseline


def resolve_url() -> str:
    """Prefer a URL set programmatically (tests use the test DB); fall back to DATABASE_URL."""
    configured = context.config.get_main_option("sqlalchemy.url")
    return configured or get_settings().database_url


def run_migrations_online() -> None:
    """Run migrations in one transaction on a non-pooled, fail-fast connection."""
    connect_args = {"connect_timeout": get_settings().db_connect_timeout_s}
    engine = create_engine(resolve_url(), poolclass=pool.NullPool, connect_args=connect_args)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=TARGET_METADATA)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()

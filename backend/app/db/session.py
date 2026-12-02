"""Synchronous SQLAlchemy engine and sessions (DB access style: 01 §5, sync only)."""

import logging
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def build_engine(url: str, connect_timeout_s: int) -> Engine:
    """Create an engine whose connection attempts fail fast instead of hanging."""
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": connect_timeout_s})


@lru_cache
def get_engine() -> Engine:
    """Return the application engine (created on first use, so imports never touch the DB)."""
    settings = get_settings()
    return build_engine(settings.database_url, settings.db_connect_timeout_s)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    session = sessionmaker(bind=get_engine())()
    try:
        yield session
    finally:
        session.close()


def database_is_reachable(engine: Engine) -> bool:
    """Run `SELECT 1`; return False (and log only the error type) if the database cannot be reached."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        logger.warning("database unreachable", extra={"error_code": type(exc).__name__.lower()})
        return False

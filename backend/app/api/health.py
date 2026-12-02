"""`GET /health` — backend liveness plus database connectivity (M0-AC3)."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.db.session import database_is_reachable, get_engine

router = APIRouter()


class HealthResponse(BaseModel):
    """Always returned with HTTP 200; `database` tells the dashboard whether Postgres answered."""

    status: Literal["ok"]
    database: Literal["ok", "unavailable"]


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Plain `def`: the DB check is blocking, so FastAPI runs it in the thread pool."""
    database_ok = database_is_reachable(get_engine())
    return HealthResponse(status="ok", database="ok" if database_ok else "unavailable")

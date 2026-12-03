"""FastAPI application factory. Run locally with: uvicorn app.main:app --host 127.0.0.1 --port 8001"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import documents, health, runs
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.request_log import RequestLogMiddleware
from app.pipeline.supervisor import start_supervisor


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the supervisor thread with the app (never at import) and stop it on shutdown."""
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    supervisor = start_supervisor(settings)
    app.state.supervisor = supervisor
    try:
        yield
    finally:
        await asyncio.to_thread(supervisor.stop)


def create_app() -> FastAPI:
    """Build the app: safe logging, CORS for the local dashboard, request log, error handler, routes."""
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="Healthcare Document Intelligence Harness", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"]
    )
    app.add_middleware(RequestLogMiddleware)  # added last = outermost: also sees CORS responses and error responses
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(runs.router)
    return app


app = create_app()

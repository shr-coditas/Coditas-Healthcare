"""FastAPI application factory. Run locally with: uvicorn app.main:app --host 127.0.0.1 --port 8001"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import documents, health
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.request_log import RequestLogMiddleware


def create_app() -> FastAPI:
    """Build the app: safe logging, CORS for the local dashboard, request log, error handler, routes."""
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title="Healthcare Document Intelligence Harness", version="0.1.0")
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["*"]
    )
    app.add_middleware(RequestLogMiddleware)  # added last = outermost: also sees CORS responses and error responses
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(documents.router)
    return app


app = create_app()

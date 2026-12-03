"""Typed application errors. Each carries a machine code; messages never contain document content."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.request_log import route_template

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base error: a stable machine `code` and the HTTP status to return."""

    code = "internal_error"
    http_status = 500

    def __init__(self, code: str | None = None, http_status: int | None = None) -> None:
        super().__init__(code or self.code)
        self.code = code or self.code
        self.http_status = http_status or self.http_status


def app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Map an `AppError` to `{"error": code}` with its status; nothing else is exposed."""
    code = exc.code if isinstance(exc, AppError) else "internal_error"
    status = exc.http_status if isinstance(exc, AppError) else 500
    logger.warning(
        "request failed", extra={"error_code": code, "status_code": status, "route": route_template(request.scope)}
    )
    return JSONResponse(status_code=status, content={"error": code})


def register_error_handlers(app: FastAPI) -> None:
    """Install the single error handler for typed application errors."""
    app.add_exception_handler(AppError, app_error_handler)

"""Request logging: exactly one allowlisted line per HTTP request (specs/06 M1; replaces uvicorn's access log).

Fields: method, route template, status code, duration in ms. Never the concrete path, query string, headers, client
address, file name or body: the middleware only reads `scope["method"]`, the matched route's template and the response
status. It is a pure ASGI middleware (not `BaseHTTPMiddleware`) so it never touches or buffers the request body, and
`request.stream()` in `app.pipeline.upload_stream` still sees the upload chunk by chunk.
"""

import logging
import time
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_LOGGER_NAME = "app.core.request_log"
UNMATCHED_ROUTE = "unmatched"  # fixed placeholder: the raw path of an unknown URL may contain anything
logger = logging.getLogger(REQUEST_LOGGER_NAME)


def route_template(scope: Scope) -> str:
    """The matched route's template (`/documents/{document_id}`), or the fixed placeholder if nothing matched."""
    path = getattr(scope.get("route"), "path", None)
    return path if isinstance(path, str) else UNMATCHED_ROUTE


def log_request(scope: Scope, status_code: int, started: float) -> None:
    """Write the one request line."""
    logger.info(
        "request handled",
        extra={
            "method": scope.get("method", ""),
            "route": route_template(scope),
            "status_code": status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000),
        },
    )


class RequestLogMiddleware:
    """Log every HTTP request once, including error responses and unhandled exceptions (logged as 500)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        outcome: dict[str, Any] = {"status": 500}  # stays 500 if an exception escapes before any response is sent

        async def send_and_note_status(message: Message) -> None:
            if message["type"] == "http.response.start":
                outcome["status"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_and_note_status)
        finally:
            log_request(scope, outcome["status"], started)

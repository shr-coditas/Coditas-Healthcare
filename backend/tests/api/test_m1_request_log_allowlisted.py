"""M1 request log: one allowlisted line per request (method, route template, status, duration), nothing else.

The lines are captured through the project's real `SafeJsonFormatter`, so the tests see exactly what stdout would show.
"""

import io
import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.logging import SafeJsonFormatter, configure_logging
from app.core.request_log import REQUEST_LOGGER_NAME, UNMATCHED_ROUTE
from app.main import app
from app.pipeline import upload
from tests.support import documents
from tests.support.api_env import ApiEnv, post_file

ALLOWED_FIELDS = {"ts", "level", "logger", "msg", "method", "route", "status_code", "duration_ms"}
CANARY_QUERY = "CANARY-QUERY-Jane-Doe"
CANARY_NAME = "CANARY-FILENAME-MRN123456"
CANARY_BODY = "CANARY-BODY-SSN-000-00-0000"
CANARY_HEADER = "CANARY-HEADER-John-Roe"
CANARY_PATH = "CANARY-PATH-secret"
ALL_CANARIES = [CANARY_QUERY, CANARY_NAME, CANARY_BODY, CANARY_HEADER, CANARY_PATH]


class Captured:
    """Everything the safe formatter wrote while a test ran."""

    def __init__(self, stream: io.StringIO) -> None:
        self.stream = stream

    @property
    def text(self) -> str:
        """All captured output."""
        return self.stream.getvalue()

    def request_lines(self) -> list[dict[str, Any]]:
        """The parsed request-log lines (other loggers' lines are ignored)."""
        entries = [json.loads(line) for line in self.text.splitlines() if line.strip()]
        return [entry for entry in entries if entry["logger"] == REQUEST_LOGGER_NAME]


@pytest.fixture
def captured() -> Iterator[Captured]:
    """Attach a handler that uses the project's safe formatter to the root logger for one test."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(SafeJsonFormatter())
    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    yield Captured(stream)
    root.removeHandler(handler)
    root.setLevel(previous_level)


def only_line(captured: Captured) -> dict[str, Any]:
    """The single request line of a one-request test, checked against the allowlist of fields."""
    [line] = captured.request_lines()
    assert set(line) == ALLOWED_FIELDS
    assert isinstance(line["duration_ms"], int) and line["duration_ms"] >= 0
    return line


def assert_no_canaries(captured: Captured) -> None:
    """No planted string, and no client address, appears anywhere in the captured output."""
    for canary in [*ALL_CANARIES, "testclient", "127.0.0.1"]:
        assert canary not in captured.text, f"{canary} leaked into the log"


@pytest.mark.db
def test_m1_request_log_allowlisted(api_env: ApiEnv, captured: Captured) -> None:
    """Canaries in the file name, query string, body, a header and the Content-Type never reach the log."""
    body = f"{CANARY_BODY} is not a document".encode()
    response = api_env.client.post(
        f"/documents?patient={CANARY_QUERY}",
        files={"file": (f"{CANARY_NAME}.pdf", body, f"application/{CANARY_NAME}")},
        headers={"X-Canary": CANARY_HEADER, "Authorization": f"Bearer {CANARY_HEADER}"},
    )
    assert response.status_code == 415
    line = only_line(captured)
    assert (line["method"], line["route"], line["status_code"]) == ("POST", "/documents", 415)
    assert line["msg"] == "request handled"
    assert_no_canaries(captured)


@pytest.mark.db
def test_m1_request_log_accepted_upload_is_logged_with_202(api_env: ApiEnv, captured: Captured) -> None:
    response = post_file(api_env.client, documents.pdf_bytes(), name=f"{CANARY_NAME}.pdf")
    assert response.status_code == 202
    line = only_line(captured)
    assert (line["method"], line["route"], line["status_code"]) == ("POST", "/documents", 202)
    assert_no_canaries(captured)


@pytest.mark.db
@pytest.mark.parametrize(
    ("suffix", "expected_route"),
    [("", "/documents/{document_id}"), ("/original", "/documents/{document_id}/original")],
)
def test_m1_request_log_uses_the_route_template_not_the_concrete_id(
    api_env: ApiEnv, captured: Captured, suffix: str, expected_route: str
) -> None:
    document_id = str(uuid.uuid4())
    response = api_env.client.get(f"/documents/{document_id}{suffix}?x={CANARY_QUERY}")
    assert response.status_code == 404
    line = only_line(captured)
    assert (line["method"], line["route"], line["status_code"]) == ("GET", expected_route, 404)
    assert document_id not in captured.text
    assert_no_canaries(captured)


def test_m1_request_log_unmatched_route_logs_a_fixed_placeholder(captured: Captured) -> None:
    response = TestClient(app).get(f"/{CANARY_PATH}/deep/path?q={CANARY_QUERY}")
    assert response.status_code == 404
    line = only_line(captured)
    assert (line["method"], line["route"], line["status_code"]) == ("GET", UNMATCHED_ROUTE, 404)
    assert_no_canaries(captured)


def test_m1_request_log_method_not_allowed_is_logged(captured: Captured) -> None:
    response = TestClient(app).delete(f"/health?x={CANARY_QUERY}")
    assert response.status_code == 405
    line = only_line(captured)
    assert (line["method"], line["status_code"]) == ("DELETE", 405)
    assert_no_canaries(captured)


def test_m1_request_log_each_request_gets_exactly_one_line(captured: Captured) -> None:
    client = TestClient(app)
    for _ in range(3):
        client.get("/health")
    lines = captured.request_lines()
    assert [(line["route"], line["status_code"]) for line in lines] == [("/health", 200)] * 3


@pytest.mark.db
@pytest.mark.parametrize(
    ("data", "status"),
    [(b"", 422), (b"%PDF-1.7\n" + b"x" * 100, 422), (b"MZ" + b"\x00" * 64, 415)],
    ids=["empty-file", "corrupt-pdf", "wrong-type"],
)
def test_m1_request_log_rejections_are_logged_with_their_status(
    api_env: ApiEnv, captured: Captured, data: bytes, status: int
) -> None:
    assert post_file(api_env.client, data, name=f"{CANARY_NAME}.pdf").status_code == status
    line = only_line(captured)
    assert (line["route"], line["status_code"]) == ("/documents", status)
    assert_no_canaries(captured)


@pytest.mark.db
def test_m1_request_log_413_is_logged_when_the_upload_is_cut_off(api_env: ApiEnv, captured: Captured) -> None:
    api_env.settings.max_upload_bytes = 1000
    assert post_file(api_env.client, b"%PDF-1.7\n" + b"x" * 5000, name=f"{CANARY_NAME}.pdf").status_code == 413
    line = only_line(captured)
    assert (line["route"], line["status_code"]) == ("/documents", 413)
    assert_no_canaries(captured)


@pytest.mark.db
def test_m1_request_log_unhandled_error_is_logged_as_500(
    api_env: ApiEnv, captured: Captured, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError(f"{CANARY_BODY} inside the exception message")

    monkeypatch.setattr(upload, "check_in_worker", explode)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post("/documents", files={"file": (f"{CANARY_NAME}.pdf", documents.pdf_bytes())})
    assert response.status_code == 500
    line = only_line(captured)
    assert (line["method"], line["route"], line["status_code"]) == ("POST", "/documents", 500)
    assert_no_canaries(captured)


@pytest.mark.db
def test_m1_request_log_does_not_break_streaming_at_the_10_mib_boundary(api_env: ApiEnv, captured: Captured) -> None:
    """Streaming still works through the middleware: exactly 10 MiB is accepted, one byte more is cut off."""
    limit = api_env.settings.max_upload_bytes
    header = documents.real_png()
    exact = header + b"\x00" * (limit - len(header))
    assert post_file(api_env.client, exact).status_code == 202
    assert post_file(api_env.client, exact + b"\x00").status_code == 413
    assert [line["status_code"] for line in captured.request_lines()] == [202, 413]


def test_m1_request_log_lifespan_and_non_http_scopes_pass_through(captured: Captured) -> None:
    with TestClient(app) as client:  # runs the ASGI lifespan scope through the middleware
        assert client.get("/health").status_code == 200
    assert len(captured.request_lines()) == 1


def test_m1_request_log_uvicorn_access_log_is_silenced() -> None:
    """uvicorn's own access line (client address, raw path, query) must not be written; the middleware replaces it."""
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    try:
        logging.getLogger("app.probe").info("control line")
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", f"/x?q={CANARY_QUERY}", "1.1", 200
        )
        assert "control line" in stream.getvalue(), "the probe must prove the handler is live"
        assert "uvicorn.access" not in stream.getvalue()
        assert CANARY_QUERY not in stream.getvalue()
    finally:
        configure_logging("INFO")  # put the normal stdout handler back for the other tests

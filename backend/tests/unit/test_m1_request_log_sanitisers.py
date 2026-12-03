"""The safe logger's `method` and `route` fields: templates and HTTP methods pass, free text is redacted."""

import json
import logging

import pytest

from app.core.logging import SafeJsonFormatter


def logged(**extra: object) -> dict[str, object]:
    """Format one record carrying `extra` through the real safe formatter and parse it."""
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    record.__dict__.update(extra)
    result: dict[str, object] = json.loads(SafeJsonFormatter().format(record))
    return result


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE", "OPTIONS"])
def test_m1_request_log_http_methods_are_kept(method: str) -> None:
    assert logged(method=method)["method"] == method


@pytest.mark.parametrize("value", ["get /documents/Jane Doe", "GET /x", "Jane", "", "G" * 40])
def test_m1_request_log_method_field_rejects_anything_else(value: str) -> None:
    assert logged(method=value)["method"] == "[redacted]"


@pytest.mark.parametrize(
    "route", ["/documents", "/documents/{document_id}", "/documents/{document_id}/original", "unmatched"]
)
def test_m1_request_log_route_templates_are_kept(route: str) -> None:
    assert logged(route=route)["route"] == route


@pytest.mark.parametrize("value", ["/documents/Jane Doe", "/documents/Jane-Doe?x=1", "/x" * 40, "/Documents"])
def test_m1_request_log_route_field_rejects_free_text(value: str) -> None:
    assert logged(route=value)["route"] == "[redacted]"


def test_m1_request_log_raw_path_is_no_longer_an_allowed_field() -> None:
    assert "path" not in logged(path="/documents/123")

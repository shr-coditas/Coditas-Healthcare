"""M0-AC4: a log call or exception carrying a canary identifier never appears in captured log output."""

import io
import json
import logging
import uuid

import pytest

from app.core.logging import configure_logging

CANARY = "Zebulon Quistgaard MRN 48213977"


@pytest.fixture
def capture() -> io.StringIO:
    """Install the real safe handler, writing to a buffer we can inspect."""
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    return buffer


def logged_lines(capture: io.StringIO) -> list[dict[str, object]]:
    """Parse the JSON lines written so far."""
    return [json.loads(line) for line in capture.getvalue().splitlines() if line]


def test_m0_ac4_string_args_are_never_rendered(capture: io.StringIO) -> None:
    logging.getLogger("t").info("patient=%s count=%d", CANARY, 3)
    out = logged_lines(capture)
    assert CANARY not in json.dumps(out)
    assert out[0]["msg"] == "patient=[str] count=3"


def test_m0_ac4_non_allowlisted_extra_is_dropped(capture: io.StringIO) -> None:
    logging.getLogger("t").info("upload", extra={"patient_name": CANARY, "upload_name": CANARY})
    out = json.dumps(logged_lines(capture))
    assert CANARY not in out and "patient_name" not in out


def test_m0_ac4_allowlisted_key_with_free_text_is_redacted(capture: io.StringIO) -> None:
    logging.getLogger("t").info("stage", extra={"stage": CANARY, "error_code": "ok_code"})
    out = logged_lines(capture)[0]
    assert out["stage"] == "[redacted]" and out["error_code"] == "ok_code"


def test_m0_ac4_identifiers_and_numbers_are_kept(capture: io.StringIO) -> None:
    run_id = uuid.uuid4()
    logging.getLogger("t").info("done run=%s", run_id, extra={"run_id": run_id, "duration_ms": 12})
    out = logged_lines(capture)[0]
    assert out["msg"] == f"done run={run_id}" and out["run_id"] == str(run_id) and out["duration_ms"] == 12


def test_m0_ac4_exception_message_is_never_written(capture: io.StringIO) -> None:
    try:
        raise ValueError(f"could not parse line for {CANARY}")
    except ValueError:
        logging.getLogger("t").exception("parse failed")
    out = logged_lines(capture)[0]
    assert CANARY not in json.dumps(out)
    assert out["exception"]["exc_type"] == "ValueError"  # type: ignore[index]
    assert out["exception"]["frames"]  # type: ignore[index]


def test_m0_ac4_output_is_one_json_object_per_line(capture: io.StringIO) -> None:
    logging.getLogger("t").warning("a")
    logging.getLogger("t").warning("b")
    assert [line["msg"] for line in logged_lines(capture)] == ["a", "b"]

"""Stand-in extraction workers for the supervisor tests: same signature as `extract_document`, no real extraction.

Run inside a spawned, confined worker, so they must be importable and light (no parsers, no DB). Synthetic only.
Each returns, hangs, crashes or misbehaves on purpose so the supervisor's mapping can be tested without the real
worker.
"""

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from tests.support.worker_targets import sleeper_command

MB = 1024 * 1024
EXPECTED_LIMIT_KEYS = {
    "render_dpi",
    "max_render_pixels",
    "sparse_text_min_chars",
    "ocr_page_timeout_s",
    "tesseract_cmd",
}
TESSERACT_VERSION = "5.3.3.20231005"


def page(page_no: int = 1, source: str = "pdf_text", **overrides: Any) -> dict[str, Any]:
    """One valid page entry of the worker contract."""
    entry: dict[str, Any] = {
        "page_no": page_no,
        "text_source": source,
        "ocr_confidence": None if source == "pdf_text" else 91.5,
        "line_count": 12,
        "word_count": 40,
        "rotation_corrected": 0,
        "warnings": [],
        "duration_ms": 7,
    }
    return {**entry, **overrides}


def contract(
    pages: list[dict[str, Any]] | None = None, ocr: bool | dict[str, Any] = False, **overrides: Any
) -> dict[str, Any]:
    """A valid success answer; `overrides` replace top-level keys (used to build invalid ones)."""
    pages = pages if pages is not None else [page()]
    answer = {
        "ok": True,
        "page_count": len(pages),
        "pages": pages,
        "warnings": [],
        "ocr": ocr
        if isinstance(ocr, dict)
        else ({"engine": "tesseract", "version": TESSERACT_VERSION} if ocr else None),
    }
    return {**answer, **overrides}


def check_call(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Raise (so the run fails `worker_crashed`) unless the supervisor passed what the contract says it passes."""
    assert Path(path).is_file(), "the original must exist at the storage path"
    assert file_type in {"pdf", "jpeg", "png"}
    assert set(limits) == EXPECTED_LIMIT_KEYS, "limits_dict has exactly the five documented keys"
    assert os.environ.get("OMP_THREAD_LIMIT") == "1"
    assert "DATABASE_URL" not in os.environ and "GROQ_API_KEY" not in os.environ


def valid(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """A text-layer PDF, one page; also proves the call arguments and the scrubbed environment."""
    check_call(path, file_type, limits)
    return contract()


def valid_ocr(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """Two OCRed pages with warnings and a Tesseract version."""
    check_call(path, file_type, limits)
    pages = [page(1, "ocr", warnings=["rotation_corrected"], rotation_corrected=90), page(2, "ocr")]
    return contract(pages, ocr=True, warnings=["rotation_corrected"])


def reports_limits(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """Fails (via protocol validation) unless the limits equal the sentinel values the test configured."""
    expected = {
        "render_dpi": 123,
        "max_render_pixels": 4567,
        "sparse_text_min_chars": 8,
        "ocr_page_timeout_s": 9.5,
        "tesseract_cmd": "C:/fake/tesseract.exe",
    }
    if limits != expected or os.environ.get("TESSERACT_CMD") != "C:/fake/tesseract.exe":
        return {"ok": False, "code": "extraction_failed"}
    return contract()


def ocr_unavailable(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """The documented OCR failure."""
    return {"ok": False, "code": "ocr_unavailable"}


def extraction_failed(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """The documented generic failure."""
    return {"ok": False, "code": "extraction_failed"}


def unknown_failure_code(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """A failure code outside the closed set: must be a protocol error."""
    return {"ok": False, "code": "worker_exploded"}


def with_text_field(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """A valid answer plus a `text` key: there is no field for text, so this must be rejected."""
    return {**contract(), "text": "CANARY-SMUGGLED-TEXT"}


def with_text_in_page(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """Text smuggled inside a page entry."""
    return contract([page(text="CANARY-SMUGGLED-TEXT")])


def with_text_in_warning(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """Free text where a warning code belongs."""
    return contract(warnings=["CANARY free text"])


def with_text_in_ocr_version(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """A sentence where the OCR version belongs."""
    return contract(ocr={"engine": "tesseract", "version": "CANARY free text sentence"})


def page_count_mismatch(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """`page_count` disagrees with the pages list."""
    return contract(page_count=3)


def confidence_out_of_range(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """OCR confidence above 100."""
    return contract([page(1, "ocr", ocr_confidence=250.0)], ocr=True)


def not_a_dict(path: str, file_type: str, limits: dict[str, Any]) -> list[str]:
    """Not an object at all."""
    return ["ok", "true"]


def missing_ok_flag(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """An object without the `ok` flag."""
    answer = contract()
    del answer["ok"]
    return answer


def string_ok_flag(path: str, file_type: str, limits: dict[str, Any]) -> dict[str, Any]:
    """`ok` as a string (no coercion)."""
    return contract(ok="true")


def unserialisable(path: str, file_type: str, limits: dict[str, Any]) -> Any:
    """Something JSON cannot carry: isolation reports a protocol error."""
    return {1, 2, 3}


def hang(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Never return; record this process id next to the original so the test can check it is gone."""
    Path(path + ".pid").write_text(str(os.getpid()), encoding="utf-8")
    while True:
        time.sleep(0.2)


def hang_with_child(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Start an OCR-like child and hang: after the kill neither may survive."""
    child = subprocess.Popen(sleeper_command())
    Path(path + ".pid").write_text(f"{os.getpid()},{child.pid}", encoding="utf-8")
    while True:
        time.sleep(0.2)


def crash(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Exit abruptly with no answer."""
    os._exit(3)


def hog_memory(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Allocate until the job's memory cap refuses."""
    held = []
    while True:
        held.append(bytearray(25 * MB))


def raise_with_canary(path: str, file_type: str, limits: dict[str, Any]) -> None:
    """Raise with a canary in the message; the message must never be stored, logged or returned."""
    raise ValueError("CANARY-exception-message-Jane-Doe")

"""M2 (supervisor side): the worker answer is validated strictly; anything else is a protocol error."""

from typing import Any

import pytest

from app.pipeline.extraction_result import ExtractionFailure, ExtractionSuccess, parse_worker_answer, summary_of
from tests.support.fake_extract_targets import contract, page

CANARY = "CANARY-SMUGGLED-TEXT"


def test_m2_valid_success_answer_parses_and_summary_has_no_ok_flag() -> None:
    answer = parse_worker_answer(contract([page(1), page(2, "ocr")], ocr=True, warnings=["ocr_fallback"]))
    assert isinstance(answer, ExtractionSuccess)
    summary = summary_of(answer)
    assert set(summary) == {"page_count", "pages", "warnings", "ocr"}
    assert summary["ocr"] == {"engine": "tesseract", "version": "5.3.3.20231005"}
    assert [p["text_source"] for p in summary["pages"]] == ["pdf_text", "ocr"]
    assert summary["pages"][1]["ocr_confidence"] == 91.5


def test_m2_integer_confidence_and_zero_values_are_accepted() -> None:
    answer = parse_worker_answer(contract([page(1, "ocr", ocr_confidence=0, line_count=0, word_count=0)], ocr=True))
    assert isinstance(answer, ExtractionSuccess)


@pytest.mark.parametrize("code", ["ocr_unavailable", "extraction_failed"])
def test_m2_failure_answers_parse(code: str) -> None:
    answer = parse_worker_answer({"ok": False, "code": code})
    assert answer == ExtractionFailure(ok=False, code=code)  # type: ignore[arg-type]


INVALID: list[tuple[str, Any]] = [
    ("not_a_dict", ["ok"]),
    ("none", None),
    ("string", "ok"),
    ("missing_ok", {k: v for k, v in contract().items() if k != "ok"}),
    ("ok_is_string", contract(ok="true")),
    ("ok_is_int", contract(ok=1)),
    ("extra_top_level_text", {**contract(), "text": CANARY}),
    ("extra_page_text", contract([page(text=CANARY)])),
    ("free_text_warning", contract(warnings=[CANARY])),
    ("free_text_page_warning", contract([page(warnings=[CANARY])])),
    ("ocr_version_sentence", contract(ocr={"engine": "tesseract", "version": f"{CANARY} sentence"})),
    ("ocr_engine_other", contract(ocr={"engine": "easyocr", "version": "1.0"})),
    ("ocr_extra_key", contract(ocr={"engine": "tesseract", "version": "5.3", "path": "C:/x"})),
    ("page_count_mismatch", contract(page_count=3)),
    ("page_count_zero", contract([], page_count=0)),
    ("pages_out_of_order", contract([page(2), page(1)])),
    ("duplicate_page_numbers", contract([page(1), page(1)], page_count=2)),
    ("confidence_above_100", contract([page(1, "ocr", ocr_confidence=100.5)])),
    ("negative_confidence", contract([page(1, "ocr", ocr_confidence=-1.0)])),
    ("bad_text_source", contract([page(text_source="vision")])),
    ("bad_rotation", contract([page(rotation_corrected=45)])),
    ("negative_line_count", contract([page(line_count=-1)])),
    ("negative_duration", contract([page(duration_ms=-5)])),
    ("string_line_count", contract([page(line_count="12")])),
    ("missing_page_field", contract([{k: v for k, v in page().items() if k != "duration_ms"}])),
    ("failure_unknown_code", {"ok": False, "code": "worker_exploded"}),
    ("failure_missing_code", {"ok": False}),
    ("failure_extra_field", {"ok": False, "code": "extraction_failed", "detail": CANARY}),
    ("failure_message_key", {"ok": False, "code": "extraction_failed", "message": CANARY}),
]


@pytest.mark.parametrize(("name", "value"), INVALID, ids=[name for name, _ in INVALID])
def test_m2_invalid_answers_are_rejected(name: str, value: Any) -> None:
    assert parse_worker_answer(value) is None


def test_m2_document_level_no_text_found_warning_is_allowed_but_not_on_a_page() -> None:
    assert isinstance(parse_worker_answer(contract(warnings=["no_text_found"])), ExtractionSuccess)
    assert parse_worker_answer(contract([page(warnings=["no_text_found"])])) is None

"""M2-AC9 / OBS-AC3: event models reject unknown fields and missing `detail` keys; no canary can ride along."""

import uuid
from typing import Any

import pytest
from pydantic import ValidationError

from app.pipeline.trace import (
    EVENT_MODELS,
    RunTrace,
    StageEvent,
    ToolCallEvent,
    ValidationEvent,
    stage_event,
)

CANARY = "CANARY-Jane-Doe-4471"
RUN_ID = uuid.uuid4()

# A valid example of every event type: the base for the "attach a canary" tests.
VALID_DETAIL: dict[str, dict[str, Any]] = {
    "stage": {},
    "llm_call": {},
    "tool_call": {"tool_name": "get_page"},
    "validation": {"failed_rules": [{"rule": "value_not_in_snippet", "row": 4, "test": "Glucose", "field": "value"}]},
    "guardrail": {"engine": "harness"},
    "budget_exceeded": {},
    "error": {},
}
VALID_NAME = {"stage": "text_extraction", "tool_call": "get_page"}


def fields(event_type: str, **overrides: Any) -> dict[str, Any]:
    """Valid constructor arguments for one event type (stages are roots, everything else sits under seq 1)."""
    base = {
        "run_id": RUN_ID,
        "seq": 2 if event_type != "stage" else 1,
        "parent_seq": None if event_type == "stage" else 1,
        "name": VALID_NAME.get(event_type, "some_name"),
        "outcome": "ok",
        "error_code": None,
        "duration_ms": 5,
        "detail": VALID_DETAIL[event_type],
    }
    return {**base, **overrides}


def build(event_type: str, **overrides: Any) -> Any:
    """Construct the model for `event_type` with validated defaults and `overrides`."""
    return EVENT_MODELS[event_type](**fields(event_type, **overrides))


@pytest.mark.parametrize("event_type", sorted(EVENT_MODELS))
def test_m2_ac9_every_event_type_has_a_valid_example(event_type: str) -> None:
    assert build(event_type).event_type == event_type


@pytest.mark.parametrize("event_type", sorted(EVENT_MODELS))
def test_m2_ac9_unknown_top_level_field_is_rejected(event_type: str) -> None:
    with pytest.raises(ValidationError):
        build(event_type, note=CANARY)


@pytest.mark.parametrize("event_type", sorted(EVENT_MODELS))
def test_m2_ac9_canary_cannot_be_attached_through_detail(event_type: str) -> None:
    """An extra key in `detail`, or a canary in place of a typed value, fails validation for every event type."""
    detail = {**VALID_DETAIL[event_type], "note": CANARY}
    with pytest.raises(ValidationError):
        build(event_type, detail=detail)
    with pytest.raises(ValidationError):
        build(event_type, detail=CANARY)


@pytest.mark.parametrize("event_type", sorted(EVENT_MODELS))
def test_m2_ac9_canary_cannot_be_attached_through_name_or_error_code(event_type: str) -> None:
    with pytest.raises(ValidationError):
        build(event_type, name=CANARY)
    with pytest.raises(ValidationError):
        build(event_type, outcome="error", error_code=CANARY)


@pytest.mark.parametrize("event_type", sorted(EVENT_MODELS))
def test_m2_ac9_detail_is_required(event_type: str) -> None:
    arguments = fields(event_type)
    del arguments["detail"]
    with pytest.raises(ValidationError):
        EVENT_MODELS[event_type](**arguments)


def test_m2_ac9_missing_detail_keys_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ToolCallEvent(**fields("tool_call", detail={}))
    with pytest.raises(ValidationError):
        ValidationEvent(**fields("validation", detail={}))
    rule_without_field = {"rule": "x", "row": 1, "test": "Glucose"}
    with pytest.raises(ValidationError):
        ValidationEvent(**fields("validation", detail={"failed_rules": [rule_without_field]}))


def test_m2_ac9_guardrail_engine_is_a_closed_set() -> None:
    with pytest.raises(ValidationError):
        build("guardrail", detail={"engine": "regex"})


def test_m2_ac9_stage_names_are_a_closed_list_and_stages_are_roots() -> None:
    with pytest.raises(ValidationError):
        build("stage", name="my_own_stage")
    with pytest.raises(ValidationError):
        build("stage", parent_seq=1, seq=2)


def test_m2_ac9_parent_seq_must_be_lower_than_seq() -> None:
    with pytest.raises(ValidationError):
        build("tool_call", seq=3, parent_seq=3)
    with pytest.raises(ValidationError):
        build("tool_call", seq=3, parent_seq=4)


@pytest.mark.parametrize("outcome", ["error", "rejected"])
def test_m2_ac9_error_and_rejected_need_a_code(outcome: str) -> None:
    with pytest.raises(ValidationError):
        build("tool_call", outcome=outcome, error_code=None)
    assert build("tool_call", outcome=outcome, error_code="tool_not_allowed").error_code == "tool_not_allowed"


def test_m2_ac9_tokens_exist_on_llm_calls_only() -> None:
    assert build("llm_call", input_tokens=10, output_tokens=2).input_tokens == 10
    with pytest.raises(ValidationError):
        build("tool_call", input_tokens=10)


def test_m2_ac9_seq_is_reserved_in_order() -> None:
    trace = RunTrace(RUN_ID)
    assert [trace.reserve(), trace.reserve(), trace.reserve()] == [1, 2, 3]


def test_m2_ac9_stage_event_helper_sets_outcome_from_error_code() -> None:
    trace = RunTrace(RUN_ID)
    ok = stage_event(trace, 1, "text_extraction", 12)
    failed = stage_event(trace, 1, "text_extraction", 12, "extraction_timeout")
    assert isinstance(ok, StageEvent)
    assert (ok.outcome, ok.error_code) == ("ok", None)
    assert (failed.outcome, failed.error_code) == ("error", "extraction_timeout")

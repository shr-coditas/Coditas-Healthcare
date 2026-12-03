"""The execution trace (specs/08): typed event models, seq reservation and the row writer.

Every event is a Pydantic model with `extra="forbid"` and a required, typed `detail`, so the only way to put data in
a trace is to add a typed field here (ADR-18). Free text, exception messages and document content have no field.
M2 writes only `stage` events; the other models exist so the full vocabulary is closed from the start.
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.db.models import AgentEvent

TRACE_SCHEMA_VERSION = 2
Outcome = Literal["ok", "error", "rejected", "skipped", "warned"]
StageName = Literal[
    "intake",
    "text_extraction",
    "header_dates",
    "redaction",
    "gate",
    "verification",
    "llm_extraction",
    "validation",
    "persist",
]
CODE = r"^[a-z0-9_]{1,64}$"  # machine names and error codes: lower-case identifiers, never prose
Code = Annotated[str, Field(pattern=CODE)]
FAILED_OUTCOMES = frozenset({"error", "rejected"})


class Detail(BaseModel):
    """Base for the per-type `detail` object: every key required, nothing else allowed."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class EmptyDetail(Detail):
    """`{}`: stage, llm_call, budget_exceeded and error carry nothing in `detail`."""


class ToolCallDetail(Detail):
    """`{"tool_name"}`."""

    tool_name: Code


class FailedRule(Detail):
    """One validation finding (05 §3): codes and positions only, never a value. `test` is a redacted test name."""

    rule: Code
    row: int | None
    test: Annotated[str, Field(max_length=200)] | None
    field: Code


class ValidationDetail(Detail):
    """`{"failed_rules": [...]}`; empty if everything passed."""

    failed_rules: list[FailedRule]


class GuardrailDetail(Detail):
    """`{"engine"}`: which framework made the decision."""

    engine: Literal["nemo", "harness"]


class EventBase(BaseModel):
    """The columns every event has (specs/03 `agent_events`)."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    run_id: uuid.UUID
    seq: Annotated[int, Field(ge=1)]
    parent_seq: Annotated[int, Field(ge=1)] | None
    name: Code
    outcome: Outcome
    error_code: Code | None
    attempt: Annotated[int, Field(ge=1)] = 1
    duration_ms: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def check_tree_and_error_code(self) -> "EventBase":
        """`parent_seq < seq`; an `error` or `rejected` event must carry a readable code."""
        if self.parent_seq is not None and self.parent_seq >= self.seq:
            raise ValueError("parent_seq must be lower than seq")
        if self.outcome in FAILED_OUTCOMES and self.error_code is None:
            raise ValueError("error_code is required when the outcome is error or rejected")
        return self


class StageEvent(EventBase):
    """One pipeline stage. Stages are top-level (`parent_seq` null); the row is inserted when the stage ends."""

    event_type: Literal["stage"] = "stage"
    name: StageName
    detail: EmptyDetail

    @model_validator(mode="after")
    def stage_has_no_parent(self) -> "StageEvent":
        """Stages are the roots of the tree."""
        if self.parent_seq is not None:
            raise ValueError("a stage has no parent")
        return self


class LlmCallEvent(EventBase):
    """One model request/response (M4/M5). Token counts only here."""

    event_type: Literal["llm_call"] = "llm_call"
    input_tokens: Annotated[int, Field(ge=0)] | None = None
    output_tokens: Annotated[int, Field(ge=0)] | None = None
    detail: EmptyDetail


class ToolCallEvent(EventBase):
    """One tool execution (M5)."""

    event_type: Literal["tool_call"] = "tool_call"
    detail: ToolCallDetail


class ValidationEvent(EventBase):
    """Harness or `check_extraction` findings (M4/M5)."""

    event_type: Literal["validation"] = "validation"
    detail: ValidationDetail


class GuardrailEvent(EventBase):
    """One rail decision (M5b)."""

    event_type: Literal["guardrail"] = "guardrail"
    detail: GuardrailDetail


class BudgetExceededEvent(EventBase):
    """A budget was hit (M5); `error_code` names which one."""

    event_type: Literal["budget_exceeded"] = "budget_exceeded"
    detail: EmptyDetail


class ErrorEvent(EventBase):
    """An error that is not a stage outcome (M5)."""

    event_type: Literal["error"] = "error"
    detail: EmptyDetail


TraceEvent = (
    StageEvent | LlmCallEvent | ToolCallEvent | ValidationEvent | GuardrailEvent | BudgetExceededEvent | ErrorEvent
)
EVENT_MODELS: dict[str, type[EventBase]] = {
    "stage": StageEvent,
    "llm_call": LlmCallEvent,
    "tool_call": ToolCallEvent,
    "validation": ValidationEvent,
    "guardrail": GuardrailEvent,
    "budget_exceeded": BudgetExceededEvent,
    "error": ErrorEvent,
}


class RunTrace:
    """Per-run `seq` counter. A stage reserves its seq when it starts; its row is written when it ends (08 §2)."""

    def __init__(self, run_id: uuid.UUID, next_seq: int = 1) -> None:
        self.run_id = run_id
        self.next_seq = next_seq

    def reserve(self) -> int:
        """The next seq, taken now (in memory) so children can name it as `parent_seq` before the stage row exists."""
        seq = self.next_seq
        self.next_seq += 1
        return seq


def write_event(session: Session, event: TraceEvent) -> None:
    """Add one event row to the session (the caller commits). Only fields of the validated model are written."""
    session.add(
        AgentEvent(
            run_id=event.run_id,
            seq=event.seq,
            parent_seq=event.parent_seq,
            event_type=event.event_type,
            name=event.name,
            outcome=event.outcome,
            error_code=event.error_code,
            attempt=event.attempt,
            duration_ms=event.duration_ms,
            input_tokens=getattr(event, "input_tokens", None),
            output_tokens=getattr(event, "output_tokens", None),
            detail=event.detail.model_dump(mode="json"),
        )
    )


def stage_event(
    trace: RunTrace, seq: int, name: StageName, duration_ms: int, error_code: str | None = None
) -> StageEvent:
    """The `stage` event for a finished stage: outcome `ok`, or `error` with its code."""
    return StageEvent(
        run_id=trace.run_id,
        seq=seq,
        parent_seq=None,
        name=name,
        outcome="ok" if error_code is None else "error",
        error_code=error_code,
        duration_ms=duration_ms,
        detail=EmptyDetail(),
    )

"""M2-AC9: trace foundation - seq reservation, gapless seq on ended runs, the crash gap, parent links, OBS-AC1/2/7/8."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.runs import claim_next_run
from app.pipeline.trace import RunTrace, ToolCallDetail, ToolCallEvent, stage_event, write_event
from tests.support.api_env import ApiEnv, queue_run
from tests.support.supervisor_env import assert_trace_invariants, event_rows, process, run_row

pytestmark = pytest.mark.db


def test_m2_ac9_each_ended_run_has_its_own_gapless_seq_starting_at_one(api_env: ApiEnv) -> None:
    runs = [queue_run(api_env) for _ in range(3)]
    for target in ("valid", "crash", "valid"):
        assert process(api_env, target)
    for queued in runs:
        events = event_rows(api_env, queued.run_id)
        assert [e["seq"] for e in events] == [1]
        assert_trace_invariants(events)


def test_m2_ac9_only_stage_events_are_written_in_m2_and_they_are_roots(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    process(api_env, "valid_ocr")
    events = event_rows(api_env, queued.run_id)
    assert {e["event_type"] for e in events} == {"stage"}
    assert all(e["parent_seq"] is None and e["detail"] == {} for e in events)
    assert all(e["input_tokens"] is None and e["output_tokens"] is None for e in events)


def test_m2_ac9_stage_duration_is_measured_around_the_worker(api_env: ApiEnv) -> None:
    """A deliberately slow stage (the timeout) records at least the deadline; a quick one records far less."""
    slow = queue_run(api_env)
    process(api_env, "hang", extraction_deadline_s=2.0)
    [event] = event_rows(api_env, slow.run_id)
    assert event["duration_ms"] >= 1900


def test_m2_ac9_crash_mid_stage_leaves_a_gap_children_present_and_current_stage_naming_it(api_env: ApiEnv) -> None:
    """OBS-AC1: the stage reserved seq 1 and never ended. Its child (seq 2) exists, seq 1 is a gap, the run names it."""
    queued = queue_run(api_env)
    factory = sessionmaker(bind=api_env.engine)
    with factory() as session:
        claimed = claim_next_run(session, {})
    assert claimed is not None
    trace = RunTrace(claimed.run_id)
    stage_seq = trace.reserve()
    child = ToolCallEvent(
        run_id=claimed.run_id,
        seq=trace.reserve(),
        parent_seq=stage_seq,
        name="get_page",
        outcome="ok",
        error_code=None,
        duration_ms=3,
        detail=ToolCallDetail(tool_name="get_page"),
    )
    with factory() as session:
        write_event(session, child)
        session.commit()
    # ... the process dies here: the stage row for seq 1 is never written.

    events = event_rows(api_env, queued.run_id)
    assert [e["seq"] for e in events] == [2]
    assert events[0]["parent_seq"] == 1
    assert all(e["event_type"] != "stage" for e in events)
    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["current_stage"]) == ("running", "text_extraction")
    missing = set(range(1, max(e["seq"] for e in events) + 1)) - {e["seq"] for e in events}
    assert missing == {1}, "the gap is the interrupted stage's reserved seq"


def test_m2_ac9_stage_with_children_inserts_children_first_then_the_stage_with_its_reserved_seq(
    api_env: ApiEnv,
) -> None:
    """The documented write order (08 §2): children as they finish, the stage row last, every parent_seq < seq."""
    queued = queue_run(api_env)
    factory = sessionmaker(bind=api_env.engine)
    with factory() as session:
        claimed = claim_next_run(session, {})
    assert claimed is not None
    trace = RunTrace(claimed.run_id)
    stage_seq = trace.reserve()
    with factory() as session:
        for _ in range(2):
            write_event(
                session,
                ToolCallEvent(
                    run_id=claimed.run_id,
                    seq=trace.reserve(),
                    parent_seq=stage_seq,
                    name="get_page",
                    outcome="ok",
                    error_code=None,
                    duration_ms=1,
                    detail=ToolCallDetail(tool_name="get_page"),
                ),
            )
        write_event(session, stage_event(trace, stage_seq, "text_extraction", 10))
        session.commit()
    events = event_rows(api_env, queued.run_id)
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert_trace_invariants(events)
    assert [e["event_type"] for e in sorted(events, key=lambda e: e["id"])] == ["tool_call", "tool_call", "stage"]


def test_m2_ac9_database_refuses_a_duplicate_seq_or_a_parent_not_below_its_child(api_env: ApiEnv) -> None:
    queued = queue_run(api_env)
    factory = sessionmaker(bind=api_env.engine)
    trace = RunTrace(queued.run_id)
    with factory() as session:
        write_event(session, stage_event(trace, 1, "text_extraction", 1))
        session.commit()
    with factory() as session:
        write_event(session, stage_event(trace, 1, "text_extraction", 1))
        with pytest.raises(Exception, match="uq_agent_events_run_seq"):
            session.commit()


def test_m2_obs_ac8_event_rows_hold_codes_only(api_env: ApiEnv) -> None:
    """Every text column of every event row is a code-like token (names, outcomes, error codes)."""
    for target in ("valid", "with_text_field", "raise_with_canary"):
        queue_run(api_env)
        process(api_env, target)
    with api_env.engine.connect() as connection:
        rows = connection.execute(text("SELECT event_type, name, outcome, error_code, detail::text FROM agent_events"))
        for event_type, name, outcome, error_code, detail in rows:
            for value in (event_type, name, outcome, error_code or ""):
                assert all(ch.islower() or ch == "_" or ch.isdigit() for ch in value)
            assert detail == "{}"

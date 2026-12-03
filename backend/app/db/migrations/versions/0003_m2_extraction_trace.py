"""M2: `agent_events` (the trace, specs/03 and 08) and `processing_runs.extraction_summary`.

Written out explicitly (not generated from the models) so a migration never changes when the models do.

Revision ID: 0003_m2_extraction_trace
Revises: 0002_m1_intake
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_m2_extraction_trace"
down_revision = "0002_m1_intake"
branch_labels = None
depends_on = None

EVENT_TYPES = ("stage", "llm_call", "tool_call", "validation", "guardrail", "budget_exceeded", "error")
OUTCOMES = ("ok", "error", "rejected", "skipped", "warned")


def quoted_list(values: tuple[str, ...]) -> str:
    """SQL list body for a CHECK ... IN (...) constraint; values are code constants, never user input."""
    return ", ".join(f"'{value}'" for value in values)


def create_agent_events() -> None:
    """Flat trace rows; the tree is `parent_seq`. A stage reserves its seq at start and is inserted at its end."""
    op.create_table(
        "agent_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("parent_seq", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("attempt", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("detail", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["processing_runs.id"], name="fk_agent_events_run_id", ondelete="RESTRICT"),
        sa.UniqueConstraint("run_id", "seq", name="uq_agent_events_run_seq"),
        sa.CheckConstraint("seq >= 1", name="ck_agent_events_seq_positive"),
        sa.CheckConstraint("parent_seq IS NULL OR parent_seq < seq", name="ck_agent_events_parent_before_child"),
        sa.CheckConstraint(f"event_type IN ({quoted_list(EVENT_TYPES)})", name="ck_agent_events_event_type"),
        sa.CheckConstraint(f"outcome IN ({quoted_list(OUTCOMES)})", name="ck_agent_events_outcome"),
        sa.CheckConstraint(
            "outcome NOT IN ('error', 'rejected') OR error_code IS NOT NULL", name="ck_agent_events_error_has_code"
        ),
        sa.CheckConstraint("attempt >= 1", name="ck_agent_events_attempt_positive"),
        sa.CheckConstraint("duration_ms >= 0", name="ck_agent_events_duration_non_negative"),
        sa.CheckConstraint(
            "event_type = 'llm_call' OR (input_tokens IS NULL AND output_tokens IS NULL)",
            name="ck_agent_events_tokens_only_llm_call",
        ),
        sa.CheckConstraint(
            "(input_tokens IS NULL OR input_tokens >= 0) AND (output_tokens IS NULL OR output_tokens >= 0)",
            name="ck_agent_events_tokens_non_negative",
        ),
        sa.CheckConstraint("jsonb_typeof(detail) = 'object'", name="ck_agent_events_detail_is_object"),
    )
    op.create_index("ix_agent_events_run_event_type", "agent_events", ["run_id", "event_type"])


def upgrade() -> None:
    """Create the trace table and add the extraction summary column."""
    create_agent_events()
    op.add_column("processing_runs", sa.Column("extraction_summary", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    """Undo both, in reverse order."""
    op.drop_column("processing_runs", "extraction_summary")
    op.drop_table("agent_events")

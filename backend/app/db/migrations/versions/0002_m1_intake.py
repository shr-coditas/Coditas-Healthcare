"""M1: documents, processing_runs, audit_log (specs/03 §3).

Written out explicitly (not generated from the models) so a migration never changes when the models do.

Revision ID: 0002_m1_intake
Revises: 0001_baseline
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_m1_intake"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

AUDIT_ACTIONS = (
    "document_uploaded",
    "document_rejected",
    "run_started",
    "redacted_text_viewed",
    "original_accessed",
    "result_viewed",
    "review_submitted",
    "run_reprocessed",
)
RUN_STATUSES = ("queued", "running", "completed", "failed", "blocked")
FILE_TYPES = ("pdf", "jpeg", "png")


def quoted_list(values: tuple[str, ...]) -> str:
    """SQL list body for a CHECK ... IN (...) constraint; values are code constants, never user input."""
    return ", ".join(f"'{value}'" for value in values)


def create_documents() -> None:
    """The original file's metadata; the bytes live on disk (ADR-06)."""
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("file_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(f"file_type IN ({quoted_list(FILE_TYPES)})", name="ck_documents_file_type"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_documents_sha256_hex"),
        sa.CheckConstraint("size_bytes > 0", name="ck_documents_size_positive"),
        sa.CheckConstraint("page_count >= 1", name="ck_documents_page_count_positive"),
    )
    op.create_index("ix_documents_sha256", "documents", ["sha256"])


def create_processing_runs() -> None:
    """One attempt to process a document."""
    op.create_table(
        "processing_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("current_stage", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("config_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], name="fk_processing_runs_document_id", ondelete="RESTRICT"
        ),
        sa.CheckConstraint(f"status IN ({quoted_list(RUN_STATUSES)})", name="ck_processing_runs_status"),
    )
    op.create_index(
        "ix_processing_runs_document_created", "processing_runs", ["document_id", sa.text("created_at DESC")]
    )
    op.create_index("ix_processing_runs_status", "processing_runs", ["status"])


def create_audit_log() -> None:
    """Who did what to which record; append-only by convention (03)."""
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=True),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("detail", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(f"action IN ({quoted_list(AUDIT_ACTIONS)})", name="ck_audit_log_action"),
    )
    op.create_index("ix_audit_log_target", "audit_log", ["target_type", "target_id", sa.text("created_at DESC")])


def upgrade() -> None:
    """Create the three M1 tables."""
    create_documents()
    create_processing_runs()
    create_audit_log()


def downgrade() -> None:
    """Drop them in reverse dependency order."""
    op.drop_table("audit_log")
    op.drop_table("processing_runs")
    op.drop_table("documents")

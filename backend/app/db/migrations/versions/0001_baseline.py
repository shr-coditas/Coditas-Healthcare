"""M0 baseline: empty schema. Tables are added per milestone (specs/03).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-02
"""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Nothing to create yet; establishes the migration history."""


def downgrade() -> None:
    """Nothing to drop."""

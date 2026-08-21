"""add discovery run tracking."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260818_0003"
down_revision: str | None = "20260818_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add discovery run tracking and idempotency constraints."""

    op.create_table(
        "discovery_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column(
        "drama_source_signals",
        sa.Column("discovery_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_drama_source_signals_discovery_run_id",
        "drama_source_signals",
        "discovery_runs",
        ["discovery_run_id"],
        ["id"],
    )
    op.create_index(
        "ix_drama_source_signals_discovery_run_id",
        "drama_source_signals",
        ["discovery_run_id"],
    )
    op.create_unique_constraint(
        "uq_drama_source_signals_observation",
        "drama_source_signals",
        ["candidate_id", "source", "source_url", "observed_at"],
    )
    op.add_column(
        "drama_research_queue",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "drama_research_queue",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Remove discovery run tracking."""

    op.drop_column("drama_research_queue", "completed_at")
    op.drop_column("drama_research_queue", "started_at")
    op.drop_constraint(
        "uq_drama_source_signals_observation", "drama_source_signals", type_="unique"
    )
    op.drop_index("ix_drama_source_signals_discovery_run_id", table_name="drama_source_signals")
    op.drop_constraint(
        "fk_drama_source_signals_discovery_run_id", "drama_source_signals", type_="foreignkey"
    )
    op.drop_column("drama_source_signals", "discovery_run_id")
    op.drop_table("discovery_runs")

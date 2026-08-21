"""add search result observations."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260819_0006"
down_revision: str | None = "20260819_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create table for raw search result qualification observations."""

    op.create_table(
        "search_result_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("discovery_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("result_title", sa.Text(), nullable=False),
        sa.Column("result_url", sa.Text(), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("result_type", sa.String(length=50), nullable=False),
        sa.Column("extracted_title", sa.String(length=255), nullable=True),
        sa.Column("qualification_confidence", sa.Numeric(5, 2), nullable=True),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
        sa.Column("extraction_method", sa.String(length=100), nullable=True),
        sa.Column("raw_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["discovery_run_id"], ["discovery_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_search_result_observations_discovery_run_id",
        "search_result_observations",
        ["discovery_run_id"],
    )
    op.create_index(
        "ix_search_result_observations_result_type",
        "search_result_observations",
        ["result_type"],
    )


def downgrade() -> None:
    """Drop search result observations."""

    op.drop_index(
        "ix_search_result_observations_result_type",
        table_name="search_result_observations",
    )
    op.drop_index(
        "ix_search_result_observations_discovery_run_id",
        table_name="search_result_observations",
    )
    op.drop_table("search_result_observations")

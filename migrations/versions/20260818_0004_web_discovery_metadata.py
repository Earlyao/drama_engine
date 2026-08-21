"""add web discovery evidence metadata."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260818_0004"
down_revision: str | None = "20260818_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add web discovery provenance and evidence score fields."""

    op.add_column("drama_candidates", sa.Column("discovery_query", sa.Text(), nullable=True))
    op.add_column(
        "drama_candidates",
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("drama_candidates", sa.Column("evidence_score", sa.Numeric(5, 2), nullable=True))
    op.add_column("drama_candidates", sa.Column("confidence", sa.String(length=20), nullable=True))
    op.add_column(
        "drama_candidates",
        sa.Column("score_status", sa.String(length=50), nullable=False, server_default="MEASURED"),
    )
    op.add_column("drama_source_signals", sa.Column("discovery_query", sa.Text(), nullable=True))
    op.add_column("drama_source_signals", sa.Column("snippet", sa.Text(), nullable=True))
    op.add_column(
        "drama_source_signals", sa.Column("evidence_score", sa.Numeric(5, 2), nullable=True)
    )
    op.add_column(
        "drama_source_signals", sa.Column("confidence", sa.String(length=20), nullable=True)
    )
    op.add_column(
        "drama_source_signals", sa.Column("provider", sa.String(length=100), nullable=True)
    )
    op.add_column("drama_hot_scores", sa.Column("evidence_score", sa.Numeric(5, 2), nullable=True))
    op.add_column("drama_hot_scores", sa.Column("confidence", sa.String(length=20), nullable=True))
    op.add_column(
        "drama_hot_scores",
        sa.Column("score_status", sa.String(length=50), nullable=False, server_default="MEASURED"),
    )


def downgrade() -> None:
    """Remove web discovery provenance and evidence score fields."""

    op.drop_column("drama_hot_scores", "score_status")
    op.drop_column("drama_hot_scores", "confidence")
    op.drop_column("drama_hot_scores", "evidence_score")
    op.drop_column("drama_source_signals", "provider")
    op.drop_column("drama_source_signals", "confidence")
    op.drop_column("drama_source_signals", "evidence_score")
    op.drop_column("drama_source_signals", "snippet")
    op.drop_column("drama_source_signals", "discovery_query")
    op.drop_column("drama_candidates", "score_status")
    op.drop_column("drama_candidates", "confidence")
    op.drop_column("drama_candidates", "evidence_score")
    op.drop_column("drama_candidates", "metadata")
    op.drop_column("drama_candidates", "discovery_query")

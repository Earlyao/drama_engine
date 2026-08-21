"""add hot drama discovery tables."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260818_0002"
down_revision: str | None = "20260818_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create hot drama discovery tables."""

    op.create_table(
        "drama_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("normalized_title", sa.String(length=255), nullable=False),
        sa.Column("genre", sa.String(length=100), nullable=True),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized_title", name="uq_drama_candidates_normalized_title"),
    )
    op.create_table(
        "drama_source_signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drama_title", sa.String(length=255), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("likes", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Integer(), nullable=True),
        sa.Column("shares", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_drama_source_signals_candidate_id", "drama_source_signals", ["candidate_id"]
    )
    op.create_table(
        "drama_hot_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drama_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("absolute_popularity_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("growth_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("ranking_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("freshness_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("cross_platform_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("discussion_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("hot_score", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["drama_id"], ["drama_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_hot_scores_drama_id", "drama_hot_scores", ["drama_id"])
    op.create_table(
        "drama_research_queue",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drama_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["drama_id"], ["drama_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("drama_id", name="uq_drama_research_queue_drama_id"),
    )
    op.create_index("ix_drama_research_queue_drama_id", "drama_research_queue", ["drama_id"])


def downgrade() -> None:
    """Drop hot drama discovery tables."""

    op.drop_index("ix_drama_research_queue_drama_id", table_name="drama_research_queue")
    op.drop_table("drama_research_queue")
    op.drop_index("ix_drama_hot_scores_drama_id", table_name="drama_hot_scores")
    op.drop_table("drama_hot_scores")
    op.drop_index("ix_drama_source_signals_candidate_id", table_name="drama_source_signals")
    op.drop_table("drama_source_signals")
    op.drop_table("drama_candidates")

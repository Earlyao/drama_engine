"""add research pipeline tables."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260820_0009"
down_revision: str | None = "20260820_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    """Create research task, evidence, and profile tables."""

    op.create_table(
        "research_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("queue_item_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["queue_item_id"], ["drama_research_queue.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_research_tasks_candidate_id"),
    )
    op.create_index("ix_research_tasks_candidate_id", "research_tasks", ["candidate_id"])
    op.create_index("ix_research_tasks_status", "research_tasks", ["status"])

    op.create_table(
        "research_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_task_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_title", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(length=50), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evidence_type", sa.String(length=50), nullable=False),
        sa.Column("field", sa.String(length=100), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("extraction_method", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.String(length=30), nullable=False),
        sa.Column("raw_metadata", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["research_task_id"], ["research_tasks.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "candidate_id",
            "source_url",
            "field",
            "value",
            name="uq_research_evidence_candidate_source_field_value",
        ),
    )
    op.create_index("ix_research_evidence_candidate_id", "research_evidence", ["candidate_id"])
    op.create_index("ix_research_evidence_task_id", "research_evidence", ["research_task_id"])
    op.create_index("ix_research_evidence_field", "research_evidence", ["field"])

    op.create_table(
        "research_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("canonical_title", sa.String(length=255), nullable=False),
        sa.Column("platform", sa.String(length=100), nullable=True),
        sa.Column("release_date", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=100), nullable=True),
        sa.Column("episode_count", sa.Integer(), nullable=True),
        sa.Column("genre", sa.String(length=100), nullable=True),
        sa.Column("sub_genre", sa.String(length=100), nullable=True),
        sa.Column("lead_actor", sa.String(length=100), nullable=True),
        sa.Column("lead_actress", sa.String(length=100), nullable=True),
        sa.Column("production_company", sa.String(length=255), nullable=True),
        sa.Column("popularity", _json_type(), nullable=False),
        sa.Column("conflicts", _json_type(), nullable=False),
        sa.Column("research_status", sa.String(length=30), nullable=False),
        sa.Column("research_confidence", sa.String(length=30), nullable=False),
        sa.Column("research_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("score_breakdown", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_research_profiles_candidate_id"),
    )
    op.create_index("ix_research_profiles_status", "research_profiles", ["research_status"])


def downgrade() -> None:
    """Drop research pipeline tables."""

    op.drop_index("ix_research_profiles_status", table_name="research_profiles")
    op.drop_table("research_profiles")
    op.drop_index("ix_research_evidence_field", table_name="research_evidence")
    op.drop_index("ix_research_evidence_task_id", table_name="research_evidence")
    op.drop_index("ix_research_evidence_candidate_id", table_name="research_evidence")
    op.drop_table("research_evidence")
    op.drop_index("ix_research_tasks_status", table_name="research_tasks")
    op.drop_index("ix_research_tasks_candidate_id", table_name="research_tasks")
    op.drop_table("research_tasks")

"""add candidate evaluations."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260820_0011"
down_revision: str | None = "20260820_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    """Create deterministic candidate evaluation table."""

    op.create_table(
        "candidate_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("research_profile_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("candidate_status", sa.String(length=30), nullable=False),
        sa.Column("evaluation_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("confidence", sa.String(length=30), nullable=False),
        sa.Column("recommendation", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("supporting_evidence_ids", _json_type(), nullable=False),
        sa.Column("score_breakdown", _json_type(), nullable=False),
        sa.Column("risk_flags", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["research_profile_id"], ["research_profiles.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_candidate_evaluations_candidate_id", "candidate_evaluations", ["candidate_id"]
    )
    op.create_index(
        "ix_candidate_evaluations_status", "candidate_evaluations", ["candidate_status"]
    )


def downgrade() -> None:
    """Drop deterministic candidate evaluation table."""

    op.drop_index("ix_candidate_evaluations_status", table_name="candidate_evaluations")
    op.drop_index("ix_candidate_evaluations_candidate_id", table_name="candidate_evaluations")
    op.drop_table("candidate_evaluations")

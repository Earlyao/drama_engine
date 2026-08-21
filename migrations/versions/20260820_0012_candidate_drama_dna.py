"""add candidate drama dna."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260820_0012"
down_revision: str | None = "20260820_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    """Create candidate Drama DNA table."""

    op.create_table(
        "candidate_drama_dna",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evaluation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_status", sa.String(length=30), nullable=False),
        sa.Column("overall_confidence", sa.String(length=30), nullable=False),
        sa.Column("dna_fields", _json_type(), nullable=False),
        sa.Column("supporting_evidence_ids", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["evaluation_id"], ["candidate_evaluations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    candidate_index = "ix_candidate_drama_dna_candidate_id"
    op.create_index(candidate_index, "candidate_drama_dna", ["candidate_id"])
    status_index = "ix_candidate_drama_dna_status"
    op.create_index(status_index, "candidate_drama_dna", ["candidate_status"])


def downgrade() -> None:
    """Drop candidate Drama DNA table."""

    op.drop_index("ix_candidate_drama_dna_status", table_name="candidate_drama_dna")
    op.drop_index("ix_candidate_drama_dna_candidate_id", table_name="candidate_drama_dna")
    op.drop_table("candidate_drama_dna")

"""add end-to-end creation pipeline artifacts."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260820_0013"
down_revision: str | None = "20260820_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine[object]:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    """Create blueprint, outline, script, and script evaluation tables."""

    op.create_table(
        "story_blueprints",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dna_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blueprint", _json_type(), nullable=False),
        sa.Column("evidence_ids", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["dna_id"], ["candidate_drama_dna.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_story_blueprints_candidate_id"),
    )
    op.create_index("ix_story_blueprints_candidate_id", "story_blueprints", ["candidate_id"])
    op.create_table(
        "episode_outlines",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blueprint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("episodes", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["blueprint_id"], ["story_blueprints.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_episode_outlines_candidate_id"),
    )
    op.create_index("ix_episode_outlines_candidate_id", "episode_outlines", ["candidate_id"])
    op.create_table(
        "generated_scripts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("outline_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("script", sa.Text(), nullable=False),
        sa.Column("metadata", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.ForeignKeyConstraint(["outline_id"], ["episode_outlines.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "episode_number", name="uq_generated_scripts_episode"),
    )
    op.create_index("ix_generated_scripts_candidate_id", "generated_scripts", ["candidate_id"])
    op.create_table(
        "script_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("overall_score", sa.Numeric(5, 2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("score_breakdown", _json_type(), nullable=False),
        sa.Column("risk_flags", _json_type(), nullable=False),
        sa.Column("problems", _json_type(), nullable=False),
        sa.Column("recommendations", _json_type(), nullable=False),
        sa.Column("algorithm_version", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["drama_candidates.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", name="uq_script_evaluations_candidate_id"),
    )
    op.create_index("ix_script_evaluations_candidate_id", "script_evaluations", ["candidate_id"])


def downgrade() -> None:
    """Drop creation pipeline tables."""

    op.drop_index("ix_script_evaluations_candidate_id", table_name="script_evaluations")
    op.drop_table("script_evaluations")
    op.drop_index("ix_generated_scripts_candidate_id", table_name="generated_scripts")
    op.drop_table("generated_scripts")
    op.drop_index("ix_episode_outlines_candidate_id", table_name="episode_outlines")
    op.drop_table("episode_outlines")
    op.drop_index("ix_story_blueprints_candidate_id", table_name="story_blueprints")
    op.drop_table("story_blueprints")

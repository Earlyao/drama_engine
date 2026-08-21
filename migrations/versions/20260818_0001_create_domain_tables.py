"""create domain persistence tables."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260818_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create TASK-003 domain tables."""

    op.create_table(
        "drama_samples",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("genre", sa.String(length=100), nullable=True),
        sa.Column("source_type", sa.String(length=100), nullable=False),
        sa.Column("script_text", sa.Text(), nullable=False),
        sa.Column("episode_count", sa.Integer(), nullable=True),
        sa.Column("target_audience", sa.String(length=255), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "prompt_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_type", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_type", "version", name="uq_prompt_versions_agent_version"),
    )
    op.create_table(
        "drama_dna",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sample_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("hook_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("conflict_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("emotion_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reveal_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("cliffhanger_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("character_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("production_dna", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("forbidden_elements", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["sample_id"], ["drama_samples.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sample_id", "version", name="uq_drama_dna_sample_version"),
    )
    op.create_index("ix_drama_dna_sample_id", "drama_dna", ["sample_id"])
    op.create_table(
        "story_projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("genre", sa.String(length=100), nullable=True),
        sa.Column("target_audience", sa.String(length=255), nullable=True),
        sa.Column("dna_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("constraints", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dna_id"], ["drama_dna.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_story_projects_dna_id", "story_projects", ["dna_id"])
    op.create_table(
        "story_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_index", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("logline", sa.Text(), nullable=False),
        sa.Column("world", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("protagonist", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("characters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("hidden_agenda", sa.Text(), nullable=True),
        sa.Column("core_conflict", sa.Text(), nullable=True),
        sa.Column("mystery_engine", sa.Text(), nullable=True),
        sa.Column("reveal_engine", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("emotion_engine", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("episode_engine", sa.Text(), nullable=True),
        sa.Column(
            "production_constraints", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["story_projects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "candidate_index",
            "version",
            name="uq_story_candidates_project_index_version",
        ),
    )
    op.create_index("ix_story_candidates_project_id", "story_candidates", ["project_id"])
    op.create_table(
        "agent_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_type", sa.String(length=100), nullable=False),
        sa.Column("score", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.Column("strengths", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("weaknesses", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("risks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("recommendations", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("prompt_version", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("score >= 0 AND score <= 10", name="ck_agent_evaluations_score_range"),
        sa.ForeignKeyConstraint(["candidate_id"], ["story_candidates.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["story_projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_evaluations_candidate_id", "agent_evaluations", ["candidate_id"])
    op.create_index("ix_agent_evaluations_project_id", "agent_evaluations", ["project_id"])
    op.create_table(
        "episodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("starting_state", sa.Text(), nullable=True),
        sa.Column("new_information", sa.Text(), nullable=True),
        sa.Column("conflict", sa.Text(), nullable=True),
        sa.Column("reveal", sa.Text(), nullable=True),
        sa.Column("emotion_peak", sa.Text(), nullable=True),
        sa.Column("cliffhanger", sa.Text(), nullable=True),
        sa.Column("target_state", sa.Text(), nullable=True),
        sa.Column("script", sa.Text(), nullable=True),
        sa.Column("score", sa.Numeric(precision=4, scale=2), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 10)", name="ck_episodes_score_range"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["story_projects.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "episode_number",
            "version",
            name="uq_episodes_project_number_version",
        ),
    )
    op.create_index("ix_episodes_project_id", "episodes", ["project_id"])
    op.create_table(
        "llm_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_type", sa.String(length=100), nullable=False),
        sa.Column("provider", sa.String(length=100), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("prompt_version", sa.String(length=50), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("request_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("response_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["story_candidates.id"]),
        sa.ForeignKeyConstraint(["project_id"], ["story_projects.id"]),
        sa.ForeignKeyConstraint(
            ["agent_type", "prompt_version"],
            ["prompt_versions.agent_type", "prompt_versions.version"],
            name="fk_llm_runs_prompt_version",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_llm_runs_candidate_id", "llm_runs", ["candidate_id"])
    op.create_index("ix_llm_runs_project_id", "llm_runs", ["project_id"])


def downgrade() -> None:
    """Drop TASK-003 domain tables."""

    op.drop_index("ix_llm_runs_project_id", table_name="llm_runs")
    op.drop_index("ix_llm_runs_candidate_id", table_name="llm_runs")
    op.drop_table("llm_runs")
    op.drop_index("ix_episodes_project_id", table_name="episodes")
    op.drop_table("episodes")
    op.drop_index("ix_agent_evaluations_project_id", table_name="agent_evaluations")
    op.drop_index("ix_agent_evaluations_candidate_id", table_name="agent_evaluations")
    op.drop_table("agent_evaluations")
    op.drop_index("ix_story_candidates_project_id", table_name="story_candidates")
    op.drop_table("story_candidates")
    op.drop_index("ix_story_projects_dna_id", table_name="story_projects")
    op.drop_table("story_projects")
    op.drop_index("ix_drama_dna_sample_id", table_name="drama_dna")
    op.drop_table("drama_dna")
    op.drop_table("prompt_versions")
    op.drop_table("drama_samples")

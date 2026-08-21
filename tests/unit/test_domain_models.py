"""Tests for TASK-003 SQLAlchemy domain models."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.schema import CreateTable

from drama_engine.db.base import Base
from drama_engine.db.models import (
    AgentEvaluation,
    DramaDNA,
    DramaSample,
    Episode,
    LLMRun,
    PromptVersion,
    StoryCandidate,
    StoryProject,
    new_uuid,
    utc_now,
)
from drama_engine.db.repositories import (
    AgentEvaluationRepository,
    DramaDNARepository,
    DramaSampleRepository,
    StoryCandidateRepository,
    StoryProjectRepository,
)
from drama_engine.schemas.persistence import AgentEvaluationCreate

EXPECTED_TABLES = {
    "drama_samples",
    "drama_dna",
    "story_projects",
    "story_candidates",
    "agent_evaluations",
    "prompt_versions",
    "llm_runs",
    "episodes",
}


def constraint_names(model: Any, constraint_type: type[Any]) -> set[str | None]:
    """Return constraint names for a model table."""

    return {
        constraint.name
        for constraint in model.__table__.constraints
        if isinstance(constraint, constraint_type)
    }


def test_database_initialization_metadata_contains_domain_tables() -> None:
    """All TASK-003 tables are registered on SQLAlchemy metadata."""

    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables))


def test_models_compile_for_postgresql() -> None:
    """Domain table definitions compile with PostgreSQL-specific types."""

    for table_name in EXPECTED_TABLES:
        ddl = str(
            CreateTable(Base.metadata.tables[table_name]).compile(dialect=postgresql.dialect())  # type: ignore[no-untyped-call]
        )
        assert f"CREATE TABLE {table_name}" in ddl


def test_drama_sample_creation_defaults_and_jsonb() -> None:
    """DramaSample supports UUIDs, timestamps, required fields, and JSONB metadata."""

    sample = DramaSample(
        title="Synthetic Sample",
        source_type="synthetic",
        script_text="Synthetic script only.",
        sample_metadata={"origin": "unit-test"},
    )

    assert isinstance(new_uuid(), uuid.UUID)
    assert sample.title == "Synthetic Sample"
    assert isinstance(DramaSample.__table__.c.id.type, PG_UUID)
    assert isinstance(DramaSample.__table__.c.metadata.type, JSONB)


def test_drama_dna_creation_linked_to_sample_relationship() -> None:
    """DramaSample relates to many DramaDNA rows."""

    sample = DramaSample(title="Sample", source_type="synthetic", script_text="Text")
    dna = DramaDNA(version="v1", hook_dna={"hook": "question"})
    sample.drama_dna.append(dna)

    assert dna.sample is sample
    assert sample.drama_dna == [dna]
    assert "uq_drama_dna_sample_version" in constraint_names(DramaDNA, UniqueConstraint)


def test_story_project_creation_can_reference_dna() -> None:
    """StoryProject may reference a selected DramaDNA version."""

    dna = DramaDNA(version="v1")
    project = StoryProject(name="Synthetic Project", dna=dna, constraints={"locations": 2})

    assert project.dna is dna
    assert project in dna.story_projects
    assert isinstance(StoryProject.__table__.c.constraints.type, JSONB)


def test_story_candidate_creation_and_uniqueness() -> None:
    """StoryCandidate includes flexible JSONB structures and a natural uniqueness rule."""

    project = StoryProject(name="Project")
    candidate = StoryCandidate(
        project=project,
        candidate_index=1,
        version="v1",
        title="Synthetic Candidate",
        logline="A synthetic protagonist faces a synthetic dilemma.",
        world={"city": "imagined"},
        characters=[{"role": "mentor"}],
    )

    assert candidate.project is project
    assert candidate in project.candidates
    assert isinstance(StoryCandidate.__table__.c.world.type, JSONB)
    assert "uq_story_candidates_project_index_version" in constraint_names(
        StoryCandidate, UniqueConstraint
    )


def test_agent_evaluation_creation_and_score_validation() -> None:
    """AgentEvaluation has database and application-level score validation."""

    project_id = uuid.uuid4()
    candidate_id = uuid.uuid4()
    dto = AgentEvaluationCreate(
        project_id=project_id,
        candidate_id=candidate_id,
        agent_type="HookJudge",
        score=Decimal("8.50"),
        prompt_version="v1",
        model="synthetic-model",
    )
    evaluation = AgentEvaluation(
        project_id=dto.project_id,
        candidate_id=dto.candidate_id,
        agent_type=dto.agent_type,
        score=dto.score,
        prompt_version=dto.prompt_version,
        model=dto.model,
    )

    AgentEvaluationRepository._validate_score(evaluation.score)
    with pytest.raises(ValueError):
        AgentEvaluationRepository._validate_score(Decimal("10.01"))
    with pytest.raises(ValidationError):
        AgentEvaluationCreate(
            project_id=project_id,
            candidate_id=candidate_id,
            agent_type="HookJudge",
            score=Decimal("-0.01"),
            prompt_version="v1",
            model="synthetic-model",
        )
    assert "ck_agent_evaluations_score_range" in constraint_names(AgentEvaluation, CheckConstraint)


def test_prompt_version_uniqueness() -> None:
    """PromptVersion has a unique agent/version pair."""

    assert "uq_prompt_versions_agent_version" in constraint_names(PromptVersion, UniqueConstraint)


def test_episode_uniqueness_and_score_constraint() -> None:
    """Episode has project/number/version uniqueness and score range constraint."""

    assert "uq_episodes_project_number_version" in constraint_names(Episode, UniqueConstraint)
    assert "ck_episodes_score_range" in constraint_names(Episode, CheckConstraint)


def test_relationship_graph_can_be_loaded_in_memory() -> None:
    """High-level relationship graph is explicitly navigable."""

    sample = DramaSample(title="Sample", source_type="synthetic", script_text="Text")
    dna = DramaDNA(version="v1")
    project = StoryProject(name="Project")
    candidate = StoryCandidate(
        candidate_index=1, version="v1", title="Candidate", logline="Logline"
    )
    evaluation = AgentEvaluation(
        agent_type="HookJudge", score=Decimal("7.50"), prompt_version="v1", model="m"
    )
    episode = Episode(episode_number=1, version="v1")
    prompt = PromptVersion(agent_type="HookJudge", version="v1", prompt_text="Prompt")
    llm_run = LLMRun(
        agent_type="HookJudge", provider="synthetic", model="m", prompt_version="v1", status="ok"
    )

    sample.drama_dna.append(dna)
    dna.story_projects.append(project)
    project.candidates.append(candidate)
    project.evaluations.append(evaluation)
    candidate.evaluations.append(evaluation)
    project.episodes.append(episode)
    project.llm_runs.append(llm_run)
    candidate.llm_runs.append(llm_run)
    prompt.llm_runs.append(llm_run)

    assert project.dna is dna
    assert candidate.project is project
    assert evaluation.project is project
    assert evaluation.candidate is candidate
    assert episode.project is project
    assert llm_run.project is project
    assert llm_run.candidate is candidate
    assert llm_run.prompt is prompt


def test_jsonb_fields_are_configured_for_flexible_ai_outputs() -> None:
    """Flexible AI-generated structures use PostgreSQL JSONB columns."""

    jsonb_columns = [
        DramaDNA.__table__.c.hook_dna,
        StoryCandidate.__table__.c.protagonist,
        AgentEvaluation.__table__.c.details,
        LLMRun.__table__.c.request_metadata,
    ]

    assert all(isinstance(column.type, JSONB) for column in jsonb_columns)


def test_uuid_and_timezone_aware_timestamp_helpers() -> None:
    """UUIDs are generated in Python and timestamps are timezone-aware UTC."""

    generated_id = new_uuid()
    timestamp = utc_now()

    assert isinstance(generated_id, uuid.UUID)
    assert timestamp.tzinfo is not None
    assert timestamp.utcoffset() is not None


def test_repository_classes_are_importable() -> None:
    """Basic repository modules are available for the service layer."""

    assert DramaSampleRepository is not None
    assert DramaDNARepository is not None
    assert StoryProjectRepository is not None
    assert StoryCandidateRepository is not None
    assert AgentEvaluationRepository is not None

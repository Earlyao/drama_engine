"""SQLAlchemy ORM models for Drama Engine persistence."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional, Union

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON, DateTime, Numeric

from drama_engine.db.base import Base

JSONDict = dict[str, Any]
JSONList = list[Any]
JSONValue = Union[JSONDict, JSONList]


def jsonb_type() -> JSONB:
    """Return PostgreSQL JSONB with a SQLite-compatible variant for tests."""

    return JSONB().with_variant(JSON(), "sqlite")


def new_uuid() -> uuid.UUID:
    """Generate a UUID primary key value at the application layer."""

    return uuid.uuid4()


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(timezone.utc)


class TimestampMixin:
    """Created/updated timestamp columns for mutable entities."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class CreatedAtMixin:
    """Created timestamp column for append-only entities."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class DramaSample(TimestampMixin, Base):
    """Source short-drama sample submitted for abstract DNA extraction."""

    __tablename__ = "drama_samples"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    genre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_type: Mapped[str] = mapped_column(String(100), nullable=False)
    script_text: Mapped[str] = mapped_column(Text, nullable=False)
    episode_count: Mapped[Optional[int]] = mapped_column(nullable=True)
    target_audience: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sample_metadata: Mapped[JSONValue] = mapped_column(
        "metadata", jsonb_type(), default=dict, nullable=False
    )

    drama_dna: Mapped[list[DramaDNA]] = relationship(
        back_populates="sample",
        cascade="all, delete-orphan",
    )


class DramaDNA(CreatedAtMixin, Base):
    """Abstract reusable narrative mechanisms extracted from a DramaSample."""

    __tablename__ = "drama_dna"
    __table_args__ = (
        UniqueConstraint("sample_id", "version", name="uq_drama_dna_sample_version"),
        Index("ix_drama_dna_sample_id", "sample_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    sample_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_samples.id"), nullable=False
    )
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    hook_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    conflict_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    emotion_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    reveal_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    cliffhanger_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    character_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    production_dna: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    forbidden_elements: Mapped[JSONValue] = mapped_column(
        jsonb_type(), default=list, nullable=False
    )
    confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 3), nullable=True)

    sample: Mapped[DramaSample] = relationship(back_populates="drama_dna")
    story_projects: Mapped[list[StoryProject]] = relationship(back_populates="dna")


class StoryProject(TimestampMixin, Base):
    """Original story development project."""

    __tablename__ = "story_projects"
    __table_args__ = (Index("ix_story_projects_dna_id", "dna_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    genre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    target_audience: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    dna_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_dna.id"), nullable=True
    )
    constraints: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="draft")

    dna: Mapped[Optional[DramaDNA]] = relationship(back_populates="story_projects")
    candidates: Mapped[list[StoryCandidate]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    evaluations: Mapped[list[AgentEvaluation]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    llm_runs: Mapped[list[LLMRun]] = relationship(back_populates="project")
    episodes: Mapped[list[Episode]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )


class StoryCandidate(CreatedAtMixin, Base):
    """Generated original story candidate for a StoryProject."""

    __tablename__ = "story_candidates"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "candidate_index",
            "version",
            name="uq_story_candidates_project_index_version",
        ),
        Index("ix_story_candidates_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_projects.id"), nullable=False
    )
    candidate_index: Mapped[int] = mapped_column(nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    logline: Mapped[str] = mapped_column(Text, nullable=False)
    world: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    protagonist: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    characters: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    hidden_agenda: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    core_conflict: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mystery_engine: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reveal_engine: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    emotion_engine: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    episode_engine: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    production_constraints: Mapped[JSONValue] = mapped_column(
        jsonb_type(), default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="draft")

    project: Mapped[StoryProject] = relationship(back_populates="candidates")
    evaluations: Mapped[list[AgentEvaluation]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    llm_runs: Mapped[list[LLMRun]] = relationship(back_populates="candidate")


class AgentEvaluation(CreatedAtMixin, Base):
    """Independent agent evaluation of a StoryCandidate."""

    __tablename__ = "agent_evaluations"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 10", name="ck_agent_evaluations_score_range"),
        Index("ix_agent_evaluations_project_id", "project_id"),
        Index("ix_agent_evaluations_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_projects.id"), nullable=False
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_candidates.id"), nullable=False
    )
    agent_type: Mapped[str] = mapped_column(String(100), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    strengths: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    weaknesses: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    risks: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    recommendations: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    details: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)

    project: Mapped[StoryProject] = relationship(back_populates="evaluations")
    candidate: Mapped[StoryCandidate] = relationship(back_populates="evaluations")


class PromptVersion(CreatedAtMixin, Base):
    """Versioned prompt text for an agent type."""

    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("agent_type", "version", name="uq_prompt_versions_agent_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    agent_type: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)

    llm_runs: Mapped[list[LLMRun]] = relationship(back_populates="prompt")


class LLMRun(CreatedAtMixin, Base):
    """Audit record for an LLM interaction without raw secrets or large payloads."""

    __tablename__ = "llm_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agent_type", "prompt_version"],
            ["prompt_versions.agent_type", "prompt_versions.version"],
            name="fk_llm_runs_prompt_version",
        ),
        Index("ix_llm_runs_project_id", "project_id"),
        Index("ix_llm_runs_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_projects.id"), nullable=True
    )
    candidate_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_candidates.id"), nullable=True
    )
    agent_type: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    input_tokens: Mapped[Optional[int]] = mapped_column(nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(nullable=True)
    estimated_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 6), nullable=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    request_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    response_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    project: Mapped[Optional[StoryProject]] = relationship(back_populates="llm_runs")
    candidate: Mapped[Optional[StoryCandidate]] = relationship(back_populates="llm_runs")
    prompt: Mapped[Optional[PromptVersion]] = relationship(back_populates="llm_runs")


class Episode(CreatedAtMixin, Base):
    """Generated or revised episode for a StoryProject."""

    __tablename__ = "episodes"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "episode_number",
            "version",
            name="uq_episodes_project_number_version",
        ),
        CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 10)", name="ck_episodes_score_range"
        ),
        Index("ix_episodes_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_projects.id"), nullable=False
    )
    episode_number: Mapped[int] = mapped_column(nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    starting_state: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_information: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    conflict: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reveal: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    emotion_peak: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cliffhanger: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_state: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    script: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    score: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 2), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="draft")

    project: Mapped[StoryProject] = relationship(back_populates="episodes")


class DramaCandidateRecord(TimestampMixin, Base):
    """Persisted discovered drama identity."""

    __tablename__ = "drama_candidates"
    __table_args__ = (
        UniqueConstraint("normalized_title", name="uq_drama_candidates_normalized_title"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_title: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    canonical_title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    candidate_quality: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    genre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    discovery_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    candidate_metadata: Mapped[JSONValue] = mapped_column(
        "metadata", jsonb_type(), default=dict, nullable=False
    )
    evidence_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    confidence: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    score_status: Mapped[str] = mapped_column(String(50), nullable=False, default="MEASURED")

    source_signals: Mapped[list[DramaSourceSignalRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    hot_scores: Mapped[list[DramaHotScoreRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    queue_items: Mapped[list[DramaResearchQueueItemRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    research_tasks: Mapped[list[ResearchTaskRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    research_evidence: Mapped[list[ResearchEvidenceRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    research_profile: Mapped[Optional[ResearchProfileRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    candidate_evaluations: Mapped[list[CandidateEvaluationRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    candidate_drama_dna: Mapped[list[CandidateDramaDNARecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    story_blueprints: Mapped[list[StoryBlueprintRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    episode_outlines: Mapped[list[EpisodeOutlineRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    generated_scripts: Mapped[list[GeneratedScriptRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )
    script_evaluations: Mapped[list[ScriptEvaluationRecord]] = relationship(
        back_populates="candidate", cascade="all, delete-orphan"
    )


class DramaSourceSignalRecord(CreatedAtMixin, Base):
    """Persisted source evidence for a discovered drama."""

    __tablename__ = "drama_source_signals"
    __table_args__ = (
        Index("ix_drama_source_signals_candidate_id", "candidate_id"),
        Index("ix_drama_source_signals_discovery_run_id", "discovery_run_id"),
        UniqueConstraint(
            "candidate_id",
            "source",
            "source_url",
            "observed_at",
            name="uq_drama_source_signals_observation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    discovery_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_runs.id"), nullable=True
    )
    drama_title: Mapped[str] = mapped_column(String(255), nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    rank: Mapped[Optional[int]] = mapped_column(nullable=True)
    views: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    likes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    comments: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    shares: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    discovery_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    confidence: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    provider: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    extraction_method: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    extraction_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    measurement_type: Mapped[str] = mapped_column(String(50), nullable=False, default="ESTIMATED")
    popularity_value: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    popularity_attribution: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    popularity_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="source_signals")
    discovery_run: Mapped[Optional[DiscoveryRunRecord]] = relationship(
        back_populates="source_signals"
    )


class DramaHotScoreRecord(CreatedAtMixin, Base):
    """Persisted historical hot score."""

    __tablename__ = "drama_hot_scores"
    __table_args__ = (Index("ix_drama_hot_scores_drama_id", "drama_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    drama_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    absolute_popularity_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    growth_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    ranking_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    freshness_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    cross_platform_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    discussion_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    hot_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    confidence: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    score_status: Mapped[str] = mapped_column(String(50), nullable=False, default="MEASURED")
    extraction_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="hot_scores")


class DramaResearchQueueItemRecord(TimestampMixin, Base):
    """Persisted research queue item."""

    __tablename__ = "drama_research_queue"
    __table_args__ = (
        UniqueConstraint("drama_id", name="uq_drama_research_queue_drama_id"),
        Index("ix_drama_research_queue_drama_id", "drama_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    drama_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    priority: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="queue_items")


class DiscoveryRunRecord(Base):
    """Persisted discovery run observability record."""

    __tablename__ = "discovery_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    candidate_count: Mapped[int] = mapped_column(nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(nullable=False, default=0)

    source_signals: Mapped[list[DramaSourceSignalRecord]] = relationship(
        back_populates="discovery_run"
    )


class SearchResultObservationRecord(CreatedAtMixin, Base):
    """Persisted raw search result qualification for reprocessing."""

    __tablename__ = "search_result_observations"
    __table_args__ = (
        Index("ix_search_result_observations_discovery_run_id", "discovery_run_id"),
        Index("ix_search_result_observations_result_type", "result_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    discovery_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovery_runs.id"), nullable=True
    )
    query: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(100), nullable=False)
    result_title: Mapped[str] = mapped_column(Text, nullable=False)
    result_url: Mapped[str] = mapped_column(Text, nullable=False)
    snippet: Mapped[str] = mapped_column(Text, nullable=False)
    result_type: Mapped[str] = mapped_column(String(50), nullable=False)
    extracted_title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    qualification_confidence: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    extraction_method: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    raw_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ResearchTaskRecord(TimestampMixin, Base):
    """Idempotent task for researching one discovered drama candidate."""

    __tablename__ = "research_tasks"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_research_tasks_candidate_id"),
        Index("ix_research_tasks_candidate_id", "candidate_id"),
        Index("ix_research_tasks_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    queue_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_research_queue.id"), nullable=True
    )
    priority: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    attempt_count: Mapped[int] = mapped_column(nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="research_tasks")
    queue_item: Mapped[Optional[DramaResearchQueueItemRecord]] = relationship()
    evidence: Mapped[list[ResearchEvidenceRecord]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class ResearchEvidenceRecord(CreatedAtMixin, Base):
    """Append-only researched fact with source provenance."""

    __tablename__ = "research_evidence"
    __table_args__ = (
        Index("ix_research_evidence_candidate_id", "candidate_id"),
        Index("ix_research_evidence_task_id", "research_task_id"),
        Index("ix_research_evidence_field", "field"),
        UniqueConstraint(
            "candidate_id",
            "source_url",
            "field",
            "value",
            name="uq_research_evidence_candidate_source_field_value",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    research_task_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_tasks.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(50), nullable=False)
    field: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(100), nullable=False)
    confidence: Mapped[str] = mapped_column(String(30), nullable=False)
    raw_metadata: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="research_evidence")
    task: Mapped[Optional[ResearchTaskRecord]] = relationship(back_populates="evidence")


class ResearchProfileRecord(TimestampMixin, Base):
    """Current structured research profile and score for a drama candidate."""

    __tablename__ = "research_profiles"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_research_profiles_candidate_id"),
        Index("ix_research_profiles_status", "research_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    canonical_title: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    release_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    episode_count: Mapped[Optional[int]] = mapped_column(nullable=True)
    genre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sub_genre: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    lead_actor: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    lead_actress: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    production_company: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    popularity: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    conflicts: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    field_evidence_ids: Mapped[JSONValue] = mapped_column(
        jsonb_type(), default=dict, nullable=False
    )
    research_status: Mapped[str] = mapped_column(String(30), nullable=False)
    research_confidence: Mapped[str] = mapped_column(String(30), nullable=False)
    research_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    score_breakdown: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="research_profile")


class CandidateEvaluationRecord(TimestampMixin, Base):
    """Final deterministic evaluation of a researched discovery candidate."""

    __tablename__ = "candidate_evaluations"
    __table_args__ = (
        Index("ix_candidate_evaluations_candidate_id", "candidate_id"),
        Index("ix_candidate_evaluations_status", "candidate_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    research_profile_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_profiles.id"), nullable=True
    )
    candidate_status: Mapped[str] = mapped_column(String(30), nullable=False)
    evaluation_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    confidence: Mapped[str] = mapped_column(String(30), nullable=False)
    recommendation: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_ids: Mapped[JSONValue] = mapped_column(
        jsonb_type(), default=list, nullable=False
    )
    score_breakdown: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    risk_flags: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="candidate_evaluations")
    research_profile: Mapped[Optional[ResearchProfileRecord]] = relationship()


class CandidateDramaDNARecord(TimestampMixin, Base):
    """Structured Drama DNA extracted from an evaluated discovered candidate."""

    __tablename__ = "candidate_drama_dna"
    __table_args__ = (
        Index("ix_candidate_drama_dna_candidate_id", "candidate_id"),
        Index("ix_candidate_drama_dna_status", "candidate_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("candidate_evaluations.id"), nullable=False
    )
    candidate_status: Mapped[str] = mapped_column(String(30), nullable=False)
    overall_confidence: Mapped[str] = mapped_column(String(30), nullable=False)
    dna_fields: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    supporting_evidence_ids: Mapped[JSONValue] = mapped_column(
        jsonb_type(), default=list, nullable=False
    )
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="candidate_drama_dna")
    evaluation: Mapped[CandidateEvaluationRecord] = relationship()


class StoryBlueprintRecord(TimestampMixin, Base):
    """Traceable original story blueprint generated from candidate intelligence."""

    __tablename__ = "story_blueprints"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_story_blueprints_candidate_id"),
        Index("ix_story_blueprints_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    dna_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("candidate_drama_dna.id"), nullable=False
    )
    blueprint: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    evidence_ids: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="story_blueprints")
    dna: Mapped[CandidateDramaDNARecord] = relationship()


class EpisodeOutlineRecord(TimestampMixin, Base):
    """Episode outline generated from a story blueprint."""

    __tablename__ = "episode_outlines"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_episode_outlines_candidate_id"),
        Index("ix_episode_outlines_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    blueprint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("story_blueprints.id"), nullable=False
    )
    episodes: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="episode_outlines")
    blueprint: Mapped[StoryBlueprintRecord] = relationship()


class GeneratedScriptRecord(TimestampMixin, Base):
    """Generated screenplay episode for a candidate."""

    __tablename__ = "generated_scripts"
    __table_args__ = (
        UniqueConstraint("candidate_id", "episode_number", name="uq_generated_scripts_episode"),
        Index("ix_generated_scripts_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    outline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("episode_outlines.id"), nullable=False
    )
    episode_number: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    script: Mapped[str] = mapped_column(Text, nullable=False)
    script_metadata: Mapped[JSONValue] = mapped_column(
        "metadata", jsonb_type(), default=dict, nullable=False
    )
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="generated_scripts")
    outline: Mapped[EpisodeOutlineRecord] = relationship()


class ScriptEvaluationRecord(TimestampMixin, Base):
    """Evaluation for generated scripts."""

    __tablename__ = "script_evaluations"
    __table_args__ = (
        UniqueConstraint("candidate_id", name="uq_script_evaluations_candidate_id"),
        Index("ix_script_evaluations_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_uuid)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("drama_candidates.id"), nullable=False
    )
    overall_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    score_breakdown: Mapped[JSONValue] = mapped_column(jsonb_type(), default=dict, nullable=False)
    risk_flags: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    problems: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    recommendations: Mapped[JSONValue] = mapped_column(jsonb_type(), default=list, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(50), nullable=False)

    candidate: Mapped[DramaCandidateRecord] = relationship(back_populates="script_evaluations")

"""Pydantic schemas for the candidate research pipeline."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import Field, HttpUrl

from drama_engine.schemas.common import DomainModel, NonEmptyString
from drama_engine.schemas.discovery import HotScoreComponent


class ResearchTaskPriority(str, Enum):
    """Research task priority derived from discovery queue priority."""

    HIGH = "HIGH"
    NORMAL = "NORMAL"


class ResearchTaskStatus(str, Enum):
    """Research task lifecycle states."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RETRYING = "RETRYING"
    BLOCKED = "BLOCKED"


class ResearchSourceType(str, Enum):
    """Authority categories for research evidence sources."""

    OFFICIAL_PLATFORM = "OFFICIAL_PLATFORM"
    SEARCH_RESULT = "SEARCH_RESULT"
    NEWS = "NEWS"
    VIDEO = "VIDEO"
    SOCIAL = "SOCIAL"
    RANKING = "RANKING"
    ARTICLE = "ARTICLE"
    OTHER = "OTHER"


class ResearchEvidenceType(str, Enum):
    """Kinds of facts extracted during research."""

    IDENTITY = "IDENTITY"
    POPULARITY = "POPULARITY"
    MARKET = "MARKET"
    CONTENT = "CONTENT"
    PRODUCTION = "PRODUCTION"
    ATTRIBUTE = "ATTRIBUTE"


class ResearchConfidence(str, Enum):
    """Research confidence levels."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ResearchStatus(str, Enum):
    """Candidate-level research status."""

    UNRESEARCHED = "UNRESEARCHED"
    RESEARCHING = "RESEARCHING"
    VERIFIED = "VERIFIED"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    CONFLICTED = "CONFLICTED"
    REJECTED = "REJECTED"
    READY = "READY"


class ConflictResolution(DomainModel):
    """Preserved conflicting field values and the deterministic resolution."""

    field: NonEmptyString
    values: list[str]
    sources: list[str]
    resolution: str | None = None
    resolution_confidence: ResearchConfidence
    selection_reason: str | None = None


class ResearchEvidence(DomainModel):
    """Candidate-attributed research evidence with provenance."""

    candidate_id: UUID
    research_task_id: UUID | None = None
    source: NonEmptyString
    source_url: HttpUrl
    source_title: str | None = None
    source_type: ResearchSourceType
    published_at: datetime | None = None
    content: str | None = None
    snippet: str | None = None
    collected_at: datetime
    evidence_type: ResearchEvidenceType
    field: NonEmptyString
    value: NonEmptyString
    extraction_method: NonEmptyString
    confidence: ResearchConfidence
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchScore(DomainModel):
    """Explainable score for researched candidates."""

    candidate_id: UUID
    popularity_score: HotScoreComponent
    popularity_growth_score: HotScoreComponent
    cross_source_confirmation_score: HotScoreComponent
    freshness_score: HotScoreComponent
    platform_evidence_score: HotScoreComponent
    content_completeness_score: HotScoreComponent
    evidence_confidence_score: HotScoreComponent
    research_score: HotScoreComponent
    research_confidence: ResearchConfidence
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[UUID] = Field(default_factory=list)
    calculated_at: datetime


class ResearchProfile(DomainModel):
    """Structured profile produced by the research pipeline."""

    candidate_id: UUID
    title: NonEmptyString
    canonical_title: NonEmptyString
    platform: str | None = None
    release_date: str | None = None
    status: str | None = None
    episode_count: int | None = Field(default=None, ge=1)
    genre: str | None = None
    sub_genre: str | None = None
    lead_actor: str | None = None
    lead_actress: str | None = None
    production_company: str | None = None
    popularity: dict[str, Any] = Field(default_factory=dict)
    conflicts: list[ConflictResolution] = Field(default_factory=list)
    field_evidence_ids: dict[str, list[UUID]] = Field(default_factory=dict)
    research_status: ResearchStatus
    research_confidence: ResearchConfidence
    research_score: float | None = Field(default=None, ge=0, le=100)
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime

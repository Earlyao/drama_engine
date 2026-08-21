"""Pydantic schemas for hot drama discovery."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any
from uuid import UUID

from pydantic import Field, HttpUrl

from drama_engine.schemas.common import DomainModel, NonEmptyString

HotScoreComponent = Annotated[float, Field(ge=0, le=100)]


class SearchResultType(str, Enum):
    """Qualified type for a public search result or extracted item."""

    DRAMA = "DRAMA"
    ARTICLE = "ARTICLE"
    RANKING = "RANKING"
    PLATFORM = "PLATFORM"
    CATEGORY = "CATEGORY"
    GENRE = "GENRE"
    PERSON = "PERSON"
    DATE_RANGE = "DATE_RANGE"
    NAVIGATION = "NAVIGATION"
    UNKNOWN = "UNKNOWN"


class CandidateQualification(DomainModel):
    """Deterministic qualification for a possible drama candidate."""

    result_type: SearchResultType
    extracted_title: str | None = None
    confidence: HotScoreComponent
    rejection_reason: str | None = None
    extraction_method: str | None = None


class DiscoverySourceType(str, Enum):
    """Supported discovery source categories."""

    MANUAL = "manual"
    WEB = "web"
    REDNOTE = "rednote"
    DOUYIN = "douyin"


class EvidenceConfidence(str, Enum):
    """Confidence levels for source evidence."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class MeasurementType(str, Enum):
    """Popularity measurement attribution semantics."""

    DIRECT_MEASURED = "DIRECT_MEASURED"
    CONTEXT_MEASURED = "CONTEXT_MEASURED"
    ESTIMATED = "ESTIMATED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class ScoreStatus(str, Enum):
    """Status describing whether HotScore is based on candidate-specific evidence."""

    DIRECT_MEASURED = "DIRECT_MEASURED"
    CONTEXT_MEASURED = "CONTEXT_MEASURED"
    ESTIMATED = "ESTIMATED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    MEASURED = "DIRECT_MEASURED"


class QueuePriority(str, Enum):
    """Research queue priority levels."""

    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class ResearchQueueStatus(str, Enum):
    """Research queue lifecycle states."""

    DISCOVERED = "DISCOVERED"
    QUEUED = "QUEUED"
    ANALYZING = "ANALYZING"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


class CandidateQuality(DomainModel):
    """Deterministic quality score for a candidate title."""

    raw_title: NonEmptyString
    canonical_title: NonEmptyString
    candidate_quality: HotScoreComponent
    reasons: list[str] = Field(default_factory=list)


class DramaCandidate(DomainModel):
    """Normalized candidate discovered from a public source."""

    title: NonEmptyString
    normalized_title: NonEmptyString
    raw_title: str | None = None
    canonical_title: str | None = None
    candidate_quality: HotScoreComponent | None = None
    genre: str | None = None
    source: NonEmptyString
    source_url: HttpUrl
    discovered_at: datetime
    discovery_query: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DramaSourceSignal(DomainModel):
    """Evidence collected for a drama from one source observation."""

    drama_title: NonEmptyString
    source: NonEmptyString
    source_url: HttpUrl
    rank: int | None = Field(default=None, ge=1)
    views: int | None = Field(default=None, ge=0)
    likes: int | None = Field(default=None, ge=0)
    comments: int | None = Field(default=None, ge=0)
    shares: int | None = Field(default=None, ge=0)
    published_at: datetime | None = None
    observed_at: datetime
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    discovery_query: str | None = None
    snippet: str | None = None
    evidence_score: HotScoreComponent | None = None
    confidence: EvidenceConfidence | None = None
    provider: str | None = None
    extraction_method: str | None = None
    extraction_weight: HotScoreComponent | None = None
    measurement_type: MeasurementType = MeasurementType.ESTIMATED
    popularity_value: int | None = Field(default=None, ge=0)
    popularity_attribution: str | None = None
    popularity_reason: str | None = None


class DramaHotScore(DomainModel):
    """Deterministic score breakdown for a discovered drama."""

    drama_id: UUID
    absolute_popularity_score: HotScoreComponent
    growth_score: HotScoreComponent
    ranking_score: HotScoreComponent
    freshness_score: HotScoreComponent
    cross_platform_score: HotScoreComponent
    discussion_score: HotScoreComponent
    hot_score: HotScoreComponent
    algorithm_version: NonEmptyString
    calculated_at: datetime
    evidence_score: HotScoreComponent | None = None
    confidence: EvidenceConfidence | None = None
    score_status: ScoreStatus = ScoreStatus.ESTIMATED
    extraction_weight: HotScoreComponent | None = None


class DramaResearchQueueItem(DomainModel):
    """Research queue item for a hot drama."""

    drama_id: UUID
    priority: QueuePriority
    status: ResearchQueueStatus
    reason: NonEmptyString
    created_at: datetime

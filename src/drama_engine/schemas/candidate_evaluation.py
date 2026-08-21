"""Schemas for final candidate evaluation."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import Field

from drama_engine.schemas.common import DomainModel, NonEmptyString
from drama_engine.schemas.discovery import HotScoreComponent


class CandidateEvaluationStatus(str, Enum):
    """Final candidate evaluation statuses."""

    READY = "READY"
    REVIEW = "REVIEW"
    REJECTED = "REJECTED"


class CandidateEvaluation(DomainModel):
    """Deterministic final evaluation of a researched candidate."""

    candidate_id: UUID
    research_profile_id: UUID | None = None
    candidate_status: CandidateEvaluationStatus
    evaluation_score: HotScoreComponent
    confidence: NonEmptyString
    recommendation: NonEmptyString
    reason: NonEmptyString
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    risk_flags: list[str] = Field(default_factory=list)
    algorithm_version: NonEmptyString
    created_at: datetime

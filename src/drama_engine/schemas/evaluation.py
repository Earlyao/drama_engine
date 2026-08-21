"""Pydantic schemas for independent evaluations and jury results."""

from __future__ import annotations

from enum import Enum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from drama_engine.schemas.common import DomainModel, JSONDict, NonEmptyString, Score, StringList


class JuryDecision(str, Enum):
    """Allowed final jury decisions."""

    PASS = "PASS"
    REVISION = "REVISION"
    REJECT = "REJECT"
    NO_PASS = "NO_PASS"


class AgentEvaluation(DomainModel):
    """Stable contract for one independent agent evaluation."""

    agent_type: NonEmptyString
    score: Score
    strengths: StringList = Field(default_factory=list)
    weaknesses: StringList = Field(default_factory=list)
    risks: StringList = Field(default_factory=list)
    recommendations: StringList = Field(default_factory=list)
    details: JSONDict = Field(default_factory=dict)


class JuryResult(DomainModel):
    """Aggregated jury result for ranking story candidates."""

    candidate_id: UUID
    hook_score: Score
    novelty_score: Score
    emotion_score: Score
    production_score: Score
    retention_score: Score
    final_score: Score
    rank: Annotated[int, Field(ge=1)]
    decision: JuryDecision
    critical_risks: StringList = Field(default_factory=list)
    revision_required: bool

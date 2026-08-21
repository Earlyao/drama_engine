"""Pydantic DTOs for persistence-facing domain contracts."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Union

from pydantic import BaseModel, ConfigDict, Field

JSONValue = Union[dict[str, Any], list[Any]]


class AgentEvaluationCreate(BaseModel):
    """Application-level validation for creating an AgentEvaluation."""

    project_id: uuid.UUID
    candidate_id: uuid.UUID
    agent_type: str
    score: Decimal = Field(ge=Decimal("0"), le=Decimal("10"))
    strengths: JSONValue = Field(default_factory=list)
    weaknesses: JSONValue = Field(default_factory=list)
    risks: JSONValue = Field(default_factory=list)
    recommendations: JSONValue = Field(default_factory=list)
    details: JSONValue = Field(default_factory=dict)
    prompt_version: str
    model: str


class AgentEvaluationRead(BaseModel):
    """Response DTO for an AgentEvaluation."""

    id: uuid.UUID
    project_id: uuid.UUID
    candidate_id: uuid.UUID
    agent_type: str
    score: Decimal
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

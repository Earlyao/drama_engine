"""Schemas for candidate-level Drama DNA extraction."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from drama_engine.schemas.common import DomainModel, NonEmptyString


class CandidateDNAField(DomainModel):
    """One extracted DNA field with provenance."""

    value: str | None = None
    confidence: NonEmptyString
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)


class CandidateDramaDNA(DomainModel):
    """Structured candidate Drama DNA with field-level evidence."""

    candidate_id: UUID
    evaluation_id: UUID
    candidate_status: NonEmptyString
    overall_confidence: NonEmptyString
    fields: dict[str, CandidateDNAField]
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    algorithm_version: NonEmptyString
    created_at: datetime

    def fields_json(self) -> dict[str, Any]:
        """Return JSON-safe field payload."""

        return {key: value.model_dump(mode="json") for key, value in self.fields.items()}

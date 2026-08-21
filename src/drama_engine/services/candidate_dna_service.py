"""Deterministic Drama DNA extraction from evaluated candidates."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from drama_engine.db.models import (
    CandidateDramaDNARecord,
    CandidateEvaluationRecord,
    ResearchProfileRecord,
)
from drama_engine.db.repositories.candidate_dna import CandidateDNARepository
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.schemas.candidate_dna import CandidateDNAField, CandidateDramaDNA

ALGORITHM_VERSION = "candidate-drama-dna-v1"
_DNA_FIELD_NAMES = (
    "premise",
    "core_hook",
    "genre",
    "protagonist",
    "antagonist_conflict",
    "core_emotional_hook",
    "story_structure_escalation",
    "audience_appeal",
    "adaptation_potential",
)


class CandidateDNAService:
    """Extract candidate Drama DNA from evaluated ResearchProfile data."""

    def __init__(
        self,
        *,
        research_repository: ResearchRepository,
        evaluation_repository: CandidateEvaluationRepository,
        dna_repository: CandidateDNARepository,
    ) -> None:
        self._research_repository = research_repository
        self._evaluation_repository = evaluation_repository
        self._dna_repository = dna_repository

    async def extract(self, candidate_id: UUID) -> CandidateDramaDNA:
        """Extract deterministic Drama DNA for READY/REVIEW candidates."""

        candidate = await self._research_repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {candidate_id}")
        evaluation = await self._evaluation_repository.get_latest(candidate_id)
        if evaluation is None:
            raise ValueError("candidate must be evaluated before DNA extraction")
        if evaluation.candidate_status == "REJECTED":
            raise ValueError("REJECTED candidates must not be processed for Drama DNA")
        profile = await self._research_repository.get_profile(candidate_id)
        if profile is None:
            raise ValueError("candidate must have a ResearchProfile before DNA extraction")
        dna = build_candidate_dna(
            candidate_id=candidate_id,
            profile=profile,
            evaluation=evaluation,
            now=datetime.now(timezone.utc),
        )
        await self._dna_repository.add(dna)
        return dna

    async def latest(self, candidate_id: UUID) -> CandidateDramaDNARecord | None:
        """Return latest persisted DNA extraction."""

        return await self._dna_repository.get_latest(candidate_id)

    async def list_latest(self) -> list[CandidateDramaDNARecord]:
        """List latest persisted DNA extractions."""

        return await self._dna_repository.list_latest()


def build_candidate_dna(
    *,
    candidate_id: UUID,
    profile: ResearchProfileRecord,
    evaluation: CandidateEvaluationRecord,
    now: datetime,
) -> CandidateDramaDNA:
    """Build a structured deterministic DNA payload from researched fields."""

    status = evaluation.candidate_status
    confidence_cap = "MEDIUM" if status == "REVIEW" else str(evaluation.confidence)
    field_ids = profile.field_evidence_ids if isinstance(profile.field_evidence_ids, dict) else {}
    fields = {name: _missing_field(confidence_cap) for name in _DNA_FIELD_NAMES}

    title_ids = _ids_for(field_ids, "title")
    if title_ids:
        fields["premise"] = CandidateDNAField(
            value=profile.title,
            confidence=_field_confidence(confidence_cap, "LOW"),
            supporting_evidence_ids=title_ids,
        )
        fields["core_hook"] = CandidateDNAField(
            value=profile.title,
            confidence=_field_confidence(confidence_cap, "LOW"),
            supporting_evidence_ids=title_ids,
        )

    genre_ids = _ids_for(field_ids, "genre")
    if profile.genre and genre_ids:
        fields["genre"] = CandidateDNAField(
            value=profile.genre,
            confidence=_field_confidence(confidence_cap, str(profile.research_confidence)),
            supporting_evidence_ids=genre_ids,
        )
        fields["core_emotional_hook"] = CandidateDNAField(
            value=f"{profile.genre} audience appeal",
            confidence=_field_confidence(confidence_cap, "LOW"),
            supporting_evidence_ids=genre_ids,
        )

    episode_ids = _ids_for(field_ids, "episode_count")
    if profile.episode_count is not None and episode_ids:
        fields["story_structure_escalation"] = CandidateDNAField(
            value=f"serialized short drama with {profile.episode_count} episodes",
            confidence=_field_confidence(confidence_cap, str(profile.research_confidence)),
            supporting_evidence_ids=episode_ids,
        )

    demand_ids = _demand_evidence_ids(field_ids)
    if demand_ids:
        fields["audience_appeal"] = CandidateDNAField(
            value="validated by researched platform/popularity evidence",
            confidence=_field_confidence(confidence_cap, str(profile.research_confidence)),
            supporting_evidence_ids=demand_ids,
        )

    eval_evidence_ids = _evaluation_evidence_ids(evaluation)
    if eval_evidence_ids:
        fields["adaptation_potential"] = CandidateDNAField(
            value=f"candidate evaluation status {evaluation.candidate_status}",
            confidence=_field_confidence(confidence_cap, str(evaluation.confidence)),
            supporting_evidence_ids=eval_evidence_ids,
        )

    supporting_ids = _unique_ids(
        evidence_id for field in fields.values() for evidence_id in field.supporting_evidence_ids
    )
    return CandidateDramaDNA(
        candidate_id=candidate_id,
        evaluation_id=evaluation.id,
        candidate_status=status,
        overall_confidence=confidence_cap,
        fields=fields,
        supporting_evidence_ids=supporting_ids,
        algorithm_version=ALGORITHM_VERSION,
        created_at=now,
    )


def _missing_field(confidence: str) -> CandidateDNAField:
    return CandidateDNAField(value=None, confidence="INSUFFICIENT_DATA", supporting_evidence_ids=[])


def _ids_for(field_ids: dict[str, Any], field: str) -> list[UUID]:
    raw = field_ids.get(field, [])
    if not isinstance(raw, list):
        return []
    values: list[UUID] = []
    for item in raw:
        try:
            values.append(UUID(str(item)))
        except ValueError:
            continue
    return _unique_ids(values)


def _evaluation_evidence_ids(evaluation: CandidateEvaluationRecord) -> list[UUID]:
    raw = evaluation.supporting_evidence_ids
    if not isinstance(raw, list):
        return []
    ids: list[UUID] = []
    for item in raw:
        try:
            ids.append(UUID(str(item)))
        except ValueError:
            continue
    return _unique_ids(ids)


def _unique_ids(ids: Iterable[UUID]) -> list[UUID]:
    unique: list[UUID] = []
    for item in ids:
        if item not in unique:
            unique.append(item)
    return unique


def _field_confidence(cap: str, requested: str) -> str:
    order = {"INSUFFICIENT_DATA": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}
    reverse = {value: key for key, value in order.items()}
    return reverse[min(order.get(cap, 0), order.get(requested, 0))]


def _demand_evidence_ids(field_ids: dict[str, Any]) -> list[UUID]:
    ids: list[UUID] = []
    for field in ("views", "ranking", "platform"):
        ids.extend(_ids_for(field_ids, field))
    return _unique_ids(ids)

"""Final deterministic evaluation layer for researched candidates."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from drama_engine.db.models import (
    CandidateEvaluationRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
)
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.schemas.candidate_evaluation import (
    CandidateEvaluation,
    CandidateEvaluationStatus,
)

ALGORITHM_VERSION = "candidate-evaluation-v1"


class CandidateEvaluationService:
    """Evaluate researched candidates without LLMs or fabricated data."""

    def __init__(
        self,
        *,
        research_repository: ResearchRepository,
        evaluation_repository: CandidateEvaluationRepository,
    ) -> None:
        self._research_repository = research_repository
        self._evaluation_repository = evaluation_repository

    async def evaluate(self, candidate_id: UUID) -> CandidateEvaluation:
        """Evaluate one researched candidate and persist an evaluation snapshot."""

        candidate = await self._research_repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {candidate_id}")
        profile = await self._research_repository.get_profile(candidate_id)
        evidence = await self._research_repository.list_evidence(candidate_id)
        evaluation = build_candidate_evaluation(
            candidate_id=candidate_id,
            profile=profile,
            evidence=evidence,
            now=datetime.now(timezone.utc),
        )
        await self._evaluation_repository.add(evaluation)
        return evaluation

    async def latest(self, candidate_id: UUID) -> CandidateEvaluationRecord | None:
        """Return latest persisted evaluation record."""

        return await self._evaluation_repository.get_latest(candidate_id)

    async def list_latest(self) -> list[CandidateEvaluationRecord]:
        """List latest persisted evaluations."""

        return await self._evaluation_repository.list_latest()


def build_candidate_evaluation(
    *,
    candidate_id: UUID,
    profile: ResearchProfileRecord | None,
    evidence: list[ResearchEvidenceRecord],
    now: datetime,
) -> CandidateEvaluation:
    """Build a deterministic candidate evaluation from existing research state."""

    if profile is None:
        return CandidateEvaluation(
            candidate_id=candidate_id,
            candidate_status=CandidateEvaluationStatus.REJECTED,
            evaluation_score=0.0,
            confidence="INSUFFICIENT_DATA",
            recommendation="REJECT_INSUFFICIENT_EVIDENCE",
            reason="No ResearchProfile exists for this candidate.",
            supporting_evidence_ids=[],
            score_breakdown={"research_score": 0.0, "source_count": 0, "conflict_penalty": 0.0},
            risk_flags=["missing_research_profile"],
            algorithm_version=ALGORITHM_VERSION,
            created_at=now,
        )

    evidence_ids = _supporting_evidence_ids(profile)
    independent_sources = _independent_sources(evidence)
    conflicts = profile.conflicts if isinstance(profile.conflicts, list) else []
    research_score = float(profile.research_score or 0.0)
    confidence_score = _confidence_score(profile.research_confidence)
    source_score = min(15.0, len(independent_sources) * 5.0)
    provenance_score = 10.0 if evidence_ids else 0.0
    conflict_penalty = min(25.0, len(conflicts) * 10.0)
    insufficient_penalty = 25.0 if profile.research_confidence == "INSUFFICIENT_DATA" else 0.0
    evaluation_score = _clamp(
        0.65 * research_score
        + 0.15 * confidence_score
        + source_score
        + provenance_score
        - conflict_penalty
        - insufficient_penalty
    )
    risk_flags = _risk_flags(profile, evidence_ids, independent_sources, conflicts)
    status = _status_for(profile, evaluation_score, conflicts, evidence_ids)
    recommendation = _recommendation_for(status)
    reason = _reason_for(status, profile, independent_sources, conflicts)
    return CandidateEvaluation(
        candidate_id=candidate_id,
        research_profile_id=profile.id,
        candidate_status=status,
        evaluation_score=evaluation_score,
        confidence=profile.research_confidence,
        recommendation=recommendation,
        reason=reason,
        supporting_evidence_ids=evidence_ids,
        score_breakdown={
            "research_score": research_score,
            "confidence_score": confidence_score,
            "independent_source_count": len(independent_sources),
            "source_score": source_score,
            "provenance_score": provenance_score,
            "conflict_penalty": conflict_penalty,
            "insufficient_penalty": insufficient_penalty,
        },
        risk_flags=risk_flags,
        algorithm_version=ALGORITHM_VERSION,
        created_at=now,
    )


def _supporting_evidence_ids(profile: ResearchProfileRecord) -> list[UUID]:
    raw = profile.field_evidence_ids if isinstance(profile.field_evidence_ids, dict) else {}
    ids: list[UUID] = []
    for values in raw.values():
        if not isinstance(values, list):
            continue
        for value in values:
            try:
                evidence_id = UUID(str(value))
            except ValueError:
                continue
            if evidence_id not in ids:
                ids.append(evidence_id)
    return ids


def _independent_sources(evidence: list[ResearchEvidenceRecord]) -> set[str]:
    domains: set[str] = set()
    for item in evidence:
        if item.source == "discovery_candidate" or "://" not in item.source_url:
            continue
        host = item.source_url.split("/")[2].removeprefix("www.").removeprefix("m.")
        domains.add(host)
    return domains


def _confidence_score(confidence: str) -> float:
    return {
        "HIGH": 100.0,
        "MEDIUM": 70.0,
        "LOW": 35.0,
        "INSUFFICIENT_DATA": 0.0,
    }.get(confidence, 0.0)


def _status_for(
    profile: ResearchProfileRecord,
    evaluation_score: float,
    conflicts: list[object],
    evidence_ids: list[UUID],
) -> CandidateEvaluationStatus:
    if profile.research_confidence == "INSUFFICIENT_DATA" or not evidence_ids:
        return CandidateEvaluationStatus.REJECTED
    if profile.research_status == "LOW_CONFIDENCE" and evaluation_score < 35:
        return CandidateEvaluationStatus.REJECTED
    if conflicts or profile.research_status == "CONFLICTED":
        return CandidateEvaluationStatus.REVIEW
    if profile.research_confidence == "HIGH" and evaluation_score >= 55:
        return CandidateEvaluationStatus.READY
    return CandidateEvaluationStatus.REVIEW


def _recommendation_for(status: CandidateEvaluationStatus) -> str:
    return {
        CandidateEvaluationStatus.READY: "PROCEED_TO_DNA_REVIEW",
        CandidateEvaluationStatus.REVIEW: "HUMAN_REVIEW_REQUIRED",
        CandidateEvaluationStatus.REJECTED: "REJECT_INSUFFICIENT_EVIDENCE",
    }[status]


def _reason_for(
    status: CandidateEvaluationStatus,
    profile: ResearchProfileRecord,
    independent_sources: set[str],
    conflicts: list[object],
) -> str:
    if status is CandidateEvaluationStatus.READY:
        return "High-confidence research profile with supported fields and no blocking conflicts."
    if status is CandidateEvaluationStatus.REVIEW:
        if conflicts:
            return "Candidate has useful evidence, but conflicts require review."
        return (
            f"Candidate has {len(independent_sources)} independent source(s), "
            "but evidence remains incomplete."
        )
    if profile.research_confidence == "INSUFFICIENT_DATA":
        return "Research found insufficient independent evidence."
    return "Research profile is unreliable or lacks field provenance."


def _risk_flags(
    profile: ResearchProfileRecord,
    evidence_ids: list[UUID],
    independent_sources: set[str],
    conflicts: list[object],
) -> list[str]:
    flags: list[str] = []
    if profile.research_confidence in {"LOW", "INSUFFICIENT_DATA"}:
        flags.append("low_research_confidence")
    if conflicts:
        flags.append("conflicting_research_evidence")
    if not evidence_ids:
        flags.append("missing_field_provenance")
    if len(independent_sources) < 2:
        flags.append("limited_independent_sources")
    return flags


def _clamp(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)

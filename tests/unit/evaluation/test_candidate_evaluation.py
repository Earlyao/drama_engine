"""Tests for deterministic final candidate evaluation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.db.base import Base
from drama_engine.db.models import (
    DramaCandidateRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
)
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.schemas.candidate_evaluation import CandidateEvaluationStatus
from drama_engine.services.candidate_evaluation_service import CandidateEvaluationService


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db_session:
        yield db_session
    await engine.dispose()


async def add_candidate(session: AsyncSession, title: str = "测试短剧") -> DramaCandidateRecord:
    candidate = DramaCandidateRecord(
        title=title,
        normalized_title=title,
        canonical_title=title,
        source="test",
        source_url="https://example.com/source",
        discovered_at=datetime.now(timezone.utc),
        candidate_metadata={},
    )
    session.add(candidate)
    await session.flush()
    return candidate


async def add_evidence(
    session: AsyncSession, candidate_id: UUID, field: str = "title", value: str = "测试短剧"
) -> ResearchEvidenceRecord:
    evidence = ResearchEvidenceRecord(
        candidate_id=candidate_id,
        source="test",
        source_url=f"https://source-{field}.example.com/a",
        source_title="source",
        source_type="NEWS",
        collected_at=datetime.now(timezone.utc),
        evidence_type="IDENTITY",
        field=field,
        value=value,
        extraction_method="title_direct_match",
        confidence="HIGH",
        raw_metadata={},
    )
    session.add(evidence)
    await session.flush()
    return evidence


async def add_profile(
    session: AsyncSession,
    candidate: DramaCandidateRecord,
    *,
    research_score: float,
    confidence: str,
    status: str,
    conflicts: list[dict[str, object]] | None = None,
) -> ResearchProfileRecord:
    title_evidence = await add_evidence(session, candidate.id, "title", candidate.normalized_title)
    profile = ResearchProfileRecord(
        candidate_id=candidate.id,
        title=candidate.normalized_title,
        canonical_title=candidate.normalized_title,
        popularity={},
        conflicts=conflicts or [],
        field_evidence_ids={"title": [str(title_evidence.id)]},
        research_status=status,
        research_confidence=confidence,
        research_score=Decimal(str(research_score)),
        score_breakdown={"final": {"score": research_score}},
    )
    session.add(profile)
    await session.flush()
    return profile


def service(session: AsyncSession) -> CandidateEvaluationService:
    return CandidateEvaluationService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
    )


@pytest.mark.asyncio
async def test_high_confidence_verified_candidate_can_be_ready(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    await add_profile(
        session,
        candidate,
        research_score=80,
        confidence="HIGH",
        status="VERIFIED",
    )

    evaluation = await service(session).evaluate(candidate.id)

    assert evaluation.candidate_status is CandidateEvaluationStatus.READY
    assert evaluation.recommendation == "PROCEED_TO_DNA_REVIEW"
    assert evaluation.supporting_evidence_ids


@pytest.mark.asyncio
async def test_conflicted_candidate_requires_review(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    await add_profile(
        session,
        candidate,
        research_score=70,
        confidence="HIGH",
        status="CONFLICTED",
        conflicts=[{"field": "platform", "values": ["红果", "抖音"]}],
    )

    evaluation = await service(session).evaluate(candidate.id)

    assert evaluation.candidate_status is CandidateEvaluationStatus.REVIEW
    assert "conflicting_research_evidence" in evaluation.risk_flags


@pytest.mark.asyncio
async def test_insufficient_candidate_is_rejected(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    await add_profile(
        session,
        candidate,
        research_score=0,
        confidence="INSUFFICIENT_DATA",
        status="LOW_CONFIDENCE",
    )

    evaluation = await service(session).evaluate(candidate.id)

    assert evaluation.candidate_status is CandidateEvaluationStatus.REJECTED
    assert evaluation.recommendation == "REJECT_INSUFFICIENT_EVIDENCE"


@pytest.mark.asyncio
async def test_missing_profile_is_rejected(session: AsyncSession) -> None:
    candidate = await add_candidate(session)

    evaluation = await service(session).evaluate(candidate.id)

    assert evaluation.candidate_status is CandidateEvaluationStatus.REJECTED
    assert "missing_research_profile" in evaluation.risk_flags


@pytest.mark.asyncio
async def test_evaluation_persists_and_lists_latest(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    await add_profile(session, candidate, research_score=80, confidence="HIGH", status="READY")
    eval_service = service(session)

    evaluation = await eval_service.evaluate(candidate.id)
    latest = await CandidateEvaluationRepository(session).get_latest(candidate.id)
    rows = await CandidateEvaluationRepository(session).list_latest()

    assert latest is not None
    assert latest.candidate_status == evaluation.candidate_status.value
    assert len(rows) == 1

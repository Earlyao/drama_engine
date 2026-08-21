"""Tests for candidate Drama DNA extraction."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.db.base import Base
from drama_engine.db.models import (
    CandidateEvaluationRecord,
    DramaCandidateRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
)
from drama_engine.db.repositories.candidate_dna import CandidateDNARepository
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.services.candidate_dna_service import CandidateDNAService


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db_session:
        yield db_session
    await engine.dispose()


async def add_candidate(session: AsyncSession) -> DramaCandidateRecord:
    candidate = DramaCandidateRecord(
        title="测试短剧",
        normalized_title="测试短剧",
        canonical_title="测试短剧",
        source="test",
        source_url="https://example.com/source",
        discovered_at=datetime.now(timezone.utc),
        candidate_metadata={},
    )
    session.add(candidate)
    await session.flush()
    return candidate


async def add_evidence(session: AsyncSession, candidate_id: UUID, field: str, value: str) -> UUID:
    evidence = ResearchEvidenceRecord(
        candidate_id=candidate_id,
        source="test",
        source_url=f"https://{field}.example.com/a",
        source_title="source",
        source_type="NEWS",
        collected_at=datetime.now(timezone.utc),
        evidence_type="ATTRIBUTE",
        field=field,
        value=value,
        extraction_method="candidate_context_pattern",
        confidence="HIGH",
        raw_metadata={},
    )
    session.add(evidence)
    await session.flush()
    return evidence.id


async def add_profile(
    session: AsyncSession, candidate: DramaCandidateRecord
) -> ResearchProfileRecord:
    title_id = await add_evidence(session, candidate.id, "title", candidate.normalized_title)
    genre_id = await add_evidence(session, candidate.id, "genre", "逆袭")
    episode_id = await add_evidence(session, candidate.id, "episode_count", "80")
    profile = ResearchProfileRecord(
        candidate_id=candidate.id,
        title=candidate.normalized_title,
        canonical_title=candidate.normalized_title,
        genre="逆袭",
        episode_count=80,
        popularity={},
        conflicts=[],
        field_evidence_ids={
            "title": [str(title_id)],
            "genre": [str(genre_id)],
            "episode_count": [str(episode_id)],
        },
        research_status="READY",
        research_confidence="HIGH",
        research_score=Decimal("80"),
        score_breakdown={},
    )
    session.add(profile)
    await session.flush()
    return profile


async def add_evaluation(
    session: AsyncSession,
    candidate: DramaCandidateRecord,
    profile: ResearchProfileRecord,
    *,
    status: str = "READY",
) -> CandidateEvaluationRecord:
    field_evidence_ids = cast("dict[str, Any]", profile.field_evidence_ids)
    evidence_ids = []
    for values in field_evidence_ids.values():
        evidence_ids.extend(values)
    evaluation = CandidateEvaluationRecord(
        candidate_id=candidate.id,
        research_profile_id=profile.id,
        candidate_status=status,
        evaluation_score=Decimal("80"),
        confidence="HIGH" if status == "READY" else "MEDIUM",
        recommendation="PROCEED_TO_DNA_REVIEW",
        reason="test",
        supporting_evidence_ids=evidence_ids,
        score_breakdown={},
        risk_flags=[],
        algorithm_version="test",
    )
    session.add(evaluation)
    await session.flush()
    return evaluation


def service(session: AsyncSession) -> CandidateDNAService:
    return CandidateDNAService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
    )


@pytest.mark.asyncio
async def test_ready_candidate_extracts_structured_dna(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    profile = await add_profile(session, candidate)
    await add_evaluation(session, candidate, profile, status="READY")

    dna = await service(session).extract(candidate.id)

    assert dna.candidate_status == "READY"
    assert dna.fields["genre"].value == "逆袭"
    assert dna.fields["genre"].supporting_evidence_ids
    assert dna.fields["protagonist"].value is None


@pytest.mark.asyncio
async def test_review_candidate_is_capped_to_medium_confidence(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    profile = await add_profile(session, candidate)
    await add_evaluation(session, candidate, profile, status="REVIEW")

    dna = await service(session).extract(candidate.id)

    assert dna.candidate_status == "REVIEW"
    assert dna.overall_confidence == "MEDIUM"


@pytest.mark.asyncio
async def test_rejected_candidate_is_not_processed(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    profile = await add_profile(session, candidate)
    await add_evaluation(session, candidate, profile, status="REJECTED")

    with pytest.raises(ValueError, match="REJECTED"):
        await service(session).extract(candidate.id)


@pytest.mark.asyncio
async def test_persist_and_list_latest_dna(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    profile = await add_profile(session, candidate)
    await add_evaluation(session, candidate, profile, status="READY")
    dna_service = service(session)

    await dna_service.extract(candidate.id)
    latest = await CandidateDNARepository(session).get_latest(candidate.id)
    rows = await CandidateDNARepository(session).list_latest()

    assert latest is not None
    assert len(rows) == 1

"""Tests for deterministic creation pipeline services."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.db.base import Base
from drama_engine.db.models import (
    CandidateDramaDNARecord,
    CandidateEvaluationRecord,
    DramaCandidateRecord,
)
from drama_engine.db.repositories.candidate_dna import CandidateDNARepository
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.creation_pipeline import CreationPipelineRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.services.creation_pipeline_service import CreationPipelineService


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db_session:
        yield db_session
    await engine.dispose()


async def seed_ready_candidate(session: AsyncSession) -> DramaCandidateRecord:
    candidate = DramaCandidateRecord(
        title="测试短剧",
        normalized_title="测试短剧",
        canonical_title="测试短剧",
        source="test",
        source_url="https://example.com",
        discovered_at=datetime.now(timezone.utc),
        candidate_metadata={},
    )
    session.add(candidate)
    await session.flush()
    evaluation = CandidateEvaluationRecord(
        candidate_id=candidate.id,
        candidate_status="READY",
        evaluation_score=Decimal("80"),
        confidence="HIGH",
        recommendation="PROCEED_TO_DNA_REVIEW",
        reason="test",
        supporting_evidence_ids=[],
        score_breakdown={},
        risk_flags=[],
        algorithm_version="test",
    )
    session.add(evaluation)
    await session.flush()
    dna = CandidateDramaDNARecord(
        candidate_id=candidate.id,
        evaluation_id=evaluation.id,
        candidate_status="READY",
        overall_confidence="HIGH",
        dna_fields={
            "premise": {"value": "测试短剧", "supporting_evidence_ids": [], "confidence": "LOW"},
            "genre": {"value": "逆袭", "supporting_evidence_ids": [], "confidence": "LOW"},
        },
        supporting_evidence_ids=[],
        algorithm_version="test",
    )
    session.add(dna)
    await session.flush()
    return candidate


def service(session: AsyncSession) -> CreationPipelineService:
    return CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
    )


@pytest.mark.asyncio
async def test_creation_pipeline_generates_all_artifacts(session: AsyncSession) -> None:
    candidate = await seed_ready_candidate(session)
    pipeline = service(session)

    blueprint = await pipeline.generate_blueprint(candidate.id)
    outline = await pipeline.generate_outline(candidate.id)
    scripts = await pipeline.generate_scripts(candidate.id, [1, 2, 3])
    evaluation = await pipeline.evaluate_scripts(candidate.id)

    assert blueprint.candidate_id == candidate.id
    assert len(outline.episodes) == 10
    assert len(scripts) == 3
    assert "场景一" in scripts[0].script
    assert "对白" in scripts[0].script
    assert "SCENE" not in scripts[0].script
    assert "DIALOGUE" not in scripts[0].script
    assert evaluation.status in {"PASS", "REVIEW", "FAIL"}


@pytest.mark.asyncio
async def test_creation_pipeline_is_idempotent(session: AsyncSession) -> None:
    candidate = await seed_ready_candidate(session)
    pipeline = service(session)

    first = await pipeline.generate_blueprint(candidate.id)
    second = await pipeline.generate_blueprint(candidate.id)
    outline_one = await pipeline.generate_outline(candidate.id)
    outline_two = await pipeline.generate_outline(candidate.id)
    await pipeline.generate_scripts(candidate.id, [1, 2, 3])
    scripts_two = await pipeline.generate_scripts(candidate.id, [1, 2, 3])

    assert first.id == second.id
    assert outline_one.id == outline_two.id
    assert len(scripts_two) == 3


@pytest.mark.asyncio
async def test_rejected_candidate_does_not_generate_blueprint(session: AsyncSession) -> None:
    candidate = await seed_ready_candidate(session)
    evaluation = await CandidateEvaluationRepository(session).get_latest(candidate.id)
    assert evaluation is not None
    evaluation.candidate_status = "REJECTED"

    with pytest.raises(ValueError, match="REJECTED"):
        await service(session).generate_blueprint(candidate.id)


@pytest.mark.asyncio
async def test_llm_generation_path_uses_structured_outputs(session: AsyncSession) -> None:
    from drama_engine.llm.fake import FakeLLMClient
    from drama_engine.services.creation_pipeline_service import (
        LLMEpisodeOutlineItem,
        LLMEpisodeState,
        LLMOutlineOutput,
        LLMScriptItem,
        LLMScriptOutput,
    )

    candidate = await seed_ready_candidate(session)
    outline_items = []
    previous = "初始状态"
    for number in range(1, 11):
        state = LLMEpisodeState(
            previous_state=previous,
            current_conflict=f"第{number}集冲突",
            character_goal=f"第{number}集目标",
            character_action=f"第{number}集行动",
            new_information=f"第{number}集新信息",
            reversal=f"第{number}集反转",
            consequence=f"第{number}集后果",
            next_state=f"第{number}集后状态",
            cliffhanger=f"第{number}集悬念",
        )
        previous = state.next_state
        outline_items.append(
            LLMEpisodeOutlineItem(
                episode_number=number,
                story_purpose=f"第{number}集目的",
                hook=f"第{number}集钩子",
                conflict=f"第{number}集冲突",
                escalation=f"第{number}集升级",
                turning_point=f"第{number}集转折",
                cliffhanger=state.cliffhanger,
                involved_characters=["主角", "对手"],
                story_state=state,
            )
        )
    scripts = [
        LLMScriptItem(
            episode_number=number,
            title=f"第{number}集",
            script=f"第{number}集：中文剧本\n场景一：室内\n对白：主角说话\n悬念点：第{number}集悬念",
        )
        for number in (1, 2, 3)
    ]
    fake = FakeLLMClient(
        [LLMOutlineOutput(episodes=outline_items), LLMScriptOutput(episodes=scripts)]
    )
    pipeline = CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
        llm_client=fake,
        llm_model="fake-model",
    )

    await pipeline.generate_blueprint(candidate.id)
    outline = await pipeline.generate_outline(candidate.id, use_llm=True)
    generated = await pipeline.generate_scripts(candidate.id, [1, 2, 3], use_llm=True)

    assert outline.algorithm_version.startswith("llm-")
    assert all(script.algorithm_version.startswith("llm-") for script in generated)
    assert "简体中文" in fake.requests[0]["system_prompt"]
    assert "中文剧本" in generated[0].script


@pytest.mark.asyncio
async def test_llm_outline_story_state_is_repaired(session: AsyncSession) -> None:
    from drama_engine.llm.fake import FakeLLMClient
    from drama_engine.services.creation_pipeline_service import (
        LLMEpisodeOutlineItem,
        LLMEpisodeState,
        LLMOutlineOutput,
    )

    candidate = await seed_ready_candidate(session)
    outline_items = []
    for number in range(1, 11):
        state = LLMEpisodeState(
            previous_state="错误上一状态",
            current_conflict=f"第{number}集冲突",
            character_goal=f"第{number}集目标",
            character_action=f"第{number}集行动",
            new_information=f"第{number}集新信息",
            reversal=f"第{number}集反转",
            consequence=f"第{number}集后果",
            next_state=f"第{number}集后状态",
            cliffhanger=f"第{number}集悬念",
        )
        outline_items.append(
            LLMEpisodeOutlineItem(
                episode_number=number,
                story_purpose=f"第{number}集目的",
                hook=f"第{number}集钩子",
                conflict=f"第{number}集冲突",
                escalation=f"第{number}集升级",
                turning_point=f"第{number}集转折",
                cliffhanger=state.cliffhanger,
                involved_characters=["主角", "对手"],
                story_state=state,
            )
        )
    fake = FakeLLMClient([LLMOutlineOutput(episodes=outline_items)])
    pipeline = CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
        llm_client=fake,
        llm_model="fake-model",
    )
    await pipeline.generate_blueprint(candidate.id)

    outline = await pipeline.generate_outline(candidate.id, use_llm=True)
    episodes = outline.episodes

    assert isinstance(episodes, list)
    assert episodes[1]["story_state"]["previous_state"] == episodes[0]["story_state"]["next_state"]
    assert pipeline.last_llm_metadata[0]["repair_notes"]


@pytest.mark.asyncio
async def test_llm_outline_failure_falls_back_to_deterministic(session: AsyncSession) -> None:
    from drama_engine.llm.fake import FakeLLMClient

    candidate = await seed_ready_candidate(session)
    pipeline = CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
        llm_client=FakeLLMClient([]),
        llm_model="fake-model",
    )
    await pipeline.generate_blueprint(candidate.id)

    outline = await pipeline.generate_outline(candidate.id, use_llm=True)

    assert outline.algorithm_version == "episode-outline-v1"
    assert pipeline.last_llm_metadata[-1]["status"] == "fallback"


@pytest.mark.asyncio
async def test_llm_script_failure_falls_back_to_deterministic(session: AsyncSession) -> None:
    from drama_engine.llm.fake import FakeLLMClient

    candidate = await seed_ready_candidate(session)
    pipeline = CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
        llm_client=FakeLLMClient([]),
        llm_model="fake-model",
    )
    await pipeline.generate_blueprint(candidate.id)
    await pipeline.generate_outline(candidate.id)

    scripts = await pipeline.generate_scripts(candidate.id, [1, 2, 3], use_llm=True)

    assert len(scripts) == 3
    assert all(script.algorithm_version == "three-episode-script-v1" for script in scripts)
    assert pipeline.last_llm_metadata[-1]["status"] == "fallback"

"""Regression tests for research evidence attribution and task lifecycle."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.db.base import Base
from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.discovery.search import SearchProvider, SearchResult
from drama_engine.schemas.research import (
    ResearchSourceType,
    ResearchTaskStatus,
)
from drama_engine.services.research_service import (
    ResearchEvidenceExtractor,
    ResearchService,
    SourceAuthority,
)


class StaticSearchProvider:
    provider_name = "static"

    def __init__(self, results: list[SearchResult]) -> None:
        self._results = results

    def search(self, query: str, limit: int) -> list[SearchResult]:
        return self._results[:limit]


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db_session:
        yield db_session
    await engine.dispose()


async def add_candidate(session: AsyncSession, title: str = "测试短剧A") -> DramaCandidateRecord:
    candidate = DramaCandidateRecord(
        title=title,
        normalized_title=title,
        canonical_title=title,
        source="fixture",
        source_url="https://example.com/source",
        discovered_at=datetime.now(timezone.utc),
        candidate_metadata={},
    )
    session.add(candidate)
    await session.flush()
    return candidate


def result(title: str, snippet: str, url: str = "https://example.com/a") -> SearchResult:
    return SearchResult(title=title, url=url, snippet=snippet, source="fixture")


def researched_result(
    title: str, snippet: str, url: str = "https://example.com/a", query: str = "测试短剧A"
) -> SearchResult:
    return SearchResult(title=title, url=url, snippet=snippet, source="fixture", query=query)


def test_page_level_views_are_not_attributed_to_multiple_candidates() -> None:
    candidate_id = uuid4()
    extractor = ResearchEvidenceExtractor()
    results = [
        result(
            "短剧行业报告",
            "本页面累计 views=1B。提到 测试短剧A、测试短剧B、测试短剧C。",
        )
    ]

    evidence = extractor.extract(
        candidate_id=candidate_id,
        candidate_title="测试短剧A",
        task_id=None,
        results=results,
    )

    assert not [item for item in evidence if item.field == "views"]
    assert [item for item in evidence if item.field == "popularity_context"]


def test_candidate_specific_popularity_is_extracted() -> None:
    candidate_id = uuid4()
    extractor = ResearchEvidenceExtractor()
    results = [
        result(
            "短剧榜单",
            "测试短剧A 排名 3，播放量 1.2亿。测试短剧B 播放量 5000万。",
        )
    ]

    evidence = extractor.extract(
        candidate_id=candidate_id,
        candidate_title="测试短剧A",
        task_id=None,
        results=results,
    )

    views = [item for item in evidence if item.field == "views"]
    assert len(views) == 1
    assert views[0].value == "120000000"


def test_source_authority_ranking() -> None:
    official = result("红果短剧 测试短剧A", "测试短剧A", "https://hongguo.example/a")
    social = result("小红书 测试短剧A", "测试短剧A", "https://xiaohongshu.example/a")

    assert SourceAuthority.infer_source_type(official) is ResearchSourceType.OFFICIAL_PLATFORM
    assert SourceAuthority.weight(ResearchSourceType.OFFICIAL_PLATFORM) > SourceAuthority.weight(
        SourceAuthority.infer_source_type(social)
    )


def test_research_does_not_extract_bogus_profile_fields_from_article_context() -> None:
    candidate_id = uuid4()
    extractor = ResearchEvidenceExtractor()
    results = [
        result(
            "短剧市场迎来10亿时代 红果平台上半年跑出12部短剧",
            "好一个乖乖女 带动类型与演员生态讨论，2025-06-03发布。",
            "https://news.qq.com/rain/a/example",
        )
    ]

    evidence = extractor.extract(
        candidate_id=candidate_id,
        candidate_title="好一个乖乖女",
        task_id=None,
        results=results,
    )

    fields = {item.field for item in evidence}
    assert "platform" in fields
    assert "genre" not in fields
    assert "release_date" not in fields


@pytest.mark.asyncio
async def test_research_task_creation_is_idempotent(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    queue = DramaResearchQueueItemRecord(
        drama_id=candidate.id,
        priority="P2",
        status="QUEUED",
        reason="test",
    )
    session.add(queue)
    await session.flush()
    service = ResearchService(repository=ResearchRepository(session))

    first = await service.create_tasks_from_queue()
    second = await service.create_tasks_from_queue()

    assert len(first) == 1
    assert len(second) == 1
    assert first[0].id == second[0].id
    assert first[0].priority == "HIGH"


@pytest.mark.asyncio
async def test_conflicting_evidence_is_preserved(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "冲突短剧")
    provider: SearchProvider = StaticSearchProvider(
        [
            result("冲突短剧 官方", "冲突短剧 播放量 1亿", "https://hongguo.example/a"),
            result("冲突短剧 榜单", "冲突短剧 播放量 2000万", "https://ranking.example/a"),
        ]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    assert run.profile.research_status == "CONFLICTED"
    assert run.profile.conflicts
    values = {item.value for item in run.evidence if item.field == "views"}
    assert values == {"100000000", "20000000"}


@pytest.mark.asyncio
async def test_retry_failed_task_transition(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    repo = ResearchRepository(session)
    service = ResearchService(repository=repo)
    task = await service.create_task_for_candidate(candidate.id)
    await repo.set_task_status(
        task,
        ResearchTaskStatus.RUNNING,
        now=datetime.now(timezone.utc),
    )
    await repo.set_task_status(
        task,
        ResearchTaskStatus.FAILED,
        now=datetime.now(timezone.utc),
        error="boom",
    )

    retried = await service.retry_task(task.id)

    assert retried.status == "RETRYING"


@pytest.mark.asyncio
async def test_research_task_illegal_transition_is_rejected(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    repo = ResearchRepository(session)
    task = await ResearchService(repository=repo).create_task_for_candidate(candidate.id)

    with pytest.raises(ValueError, match="illegal research task transition"):
        await repo.set_task_status(
            task,
            ResearchTaskStatus.COMPLETED,
            now=datetime.now(timezone.utc),
        )


@pytest.mark.asyncio
async def test_research_task_concurrency_claim_allows_one_worker(session: AsyncSession) -> None:
    candidate = await add_candidate(session)
    repo = ResearchRepository(session)
    task = await ResearchService(repository=repo).create_task_for_candidate(candidate.id)

    claimed = await repo.claim_task_for_run(task.id, now=datetime.now(timezone.utc))

    assert claimed.status == "RUNNING"
    with pytest.raises(ValueError, match="not runnable"):
        await repo.claim_task_for_run(task.id, now=datetime.now(timezone.utc))


@pytest.mark.asyncio
async def test_same_url_not_multiple_independent_sources(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "同源短剧")
    provider: SearchProvider = StaticSearchProvider(
        [
            researched_result("同源短剧", "同源短剧 播放量 1亿", "https://video.example/a"),
            researched_result("同源短剧", "同源短剧", "https://video.example/a"),
            researched_result("同源短剧", "同源短剧", "https://video.example/a"),
        ]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    breakdown = cast("dict[str, Any]", run.profile.score_breakdown)
    cross_source = cast("dict[str, Any]", breakdown["cross_source_confirmation"])
    assert cross_source["independent_sources"] == ["video.example"]
    assert cross_source["score"] == pytest.approx(33.33)
    assert run.profile.research_confidence == "LOW"


@pytest.mark.asyncio
async def test_evidence_source_independence_counts_domains(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "多源短剧")
    provider: SearchProvider = StaticSearchProvider(
        [
            researched_result("多源短剧", "多源短剧", "https://hongguo.example/a"),
            researched_result("多源短剧", "多源短剧", "https://news.qq.com/a"),
            researched_result("多源短剧", "多源短剧", "https://youtube.com/watch?v=1"),
        ]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    breakdown = cast("dict[str, Any]", run.profile.score_breakdown)
    cross_source = cast("dict[str, Any]", breakdown["cross_source_confirmation"])
    assert len(cross_source["independent_sources"]) == 3
    assert cross_source["score"] == 100.0


@pytest.mark.asyncio
async def test_missing_profile_fields_remain_unknown(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "只有标题")
    provider: SearchProvider = StaticSearchProvider(
        [researched_result("只有标题", "只有标题", "https://example.com/title")]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    assert run.profile.platform is None
    assert run.profile.genre is None
    assert run.profile.popularity == {}
    breakdown = cast("dict[str, Any]", run.profile.score_breakdown)
    popularity = cast("dict[str, Any]", breakdown["popularity"])
    assert popularity["status"] == "UNKNOWN"


@pytest.mark.asyncio
async def test_profile_field_provenance(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "溯源短剧")
    provider: SearchProvider = StaticSearchProvider(
        [researched_result("溯源短剧 红果", "溯源短剧 在红果播出", "https://hongguo.example/a")]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    assert run.profile.platform == "红果"
    field_evidence_ids = cast("dict[str, Any]", run.profile.field_evidence_ids)
    assert "platform" in field_evidence_ids
    assert field_evidence_ids["platform"]


@pytest.mark.asyncio
async def test_research_score_without_data_is_explainable(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "无数据短剧")
    provider: SearchProvider = StaticSearchProvider([])
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    assert float(run.profile.research_score or 0) == 0.0
    assert run.profile.research_confidence == "INSUFFICIENT_DATA"
    breakdown = cast("dict[str, Any]", run.profile.score_breakdown)
    final = cast("dict[str, Any]", breakdown["final"])
    assert final["score"] == 0.0


@pytest.mark.asyncio
async def test_research_evidence_dedup_across_reruns(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "幂等短剧")
    provider: SearchProvider = StaticSearchProvider(
        [researched_result("幂等短剧", "幂等短剧 播放量 1亿", "https://example.com/a")]
    )
    repo = ResearchRepository(session)
    service = ResearchService(repository=repo, search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    first = await service.run_task(task.id)
    second = await service.run_task(task.id)

    assert first.task.id == second.task.id
    assert len(await repo.list_evidence(candidate.id)) == len(first.evidence)


@pytest.mark.asyncio
async def test_retry_to_blocked(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "阻塞短剧")
    repo = ResearchRepository(session)
    service = ResearchService(repository=repo, max_retries=1)
    task = await service.create_task_for_candidate(candidate.id)
    await repo.set_task_status(task, ResearchTaskStatus.RUNNING, now=datetime.now(timezone.utc))
    await repo.set_task_status(task, ResearchTaskStatus.FAILED, now=datetime.now(timezone.utc))

    blocked = await service.retry_task(task.id)

    assert blocked.status == "BLOCKED"


@pytest.mark.asyncio
async def test_research_does_not_modify_discovery(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "隔离短剧")
    signal = DramaSourceSignalRecord(
        candidate_id=candidate.id,
        drama_title="隔离短剧",
        source="discovery",
        source_url="https://discovery.example/a",
        views=123,
        observed_at=datetime.now(timezone.utc),
        raw_metadata={},
        measurement_type="DIRECT_MEASURED",
    )
    hot_score = DramaHotScoreRecord(
        drama_id=candidate.id,
        absolute_popularity_score=1,
        growth_score=0,
        ranking_score=0,
        freshness_score=0,
        cross_platform_score=0,
        discussion_score=0,
        hot_score=1,
        algorithm_version="test",
        calculated_at=datetime.now(timezone.utc),
    )
    session.add_all([signal, hot_score])
    await session.flush()
    provider: SearchProvider = StaticSearchProvider(
        [researched_result("隔离短剧", "隔离短剧 播放量 1亿", "https://example.com/a")]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    await service.run_task(task.id)

    assert signal.views == 123
    assert hot_score.hot_score == 1


@pytest.mark.asyncio
async def test_research_evidence_provenance_contains_query_provider(session: AsyncSession) -> None:
    candidate = await add_candidate(session, "来源短剧")
    provider: SearchProvider = StaticSearchProvider(
        [researched_result("来源短剧", "来源短剧", "https://example.com/a", query="来源短剧 短剧")]
    )
    service = ResearchService(repository=ResearchRepository(session), search_provider=provider)
    task = await service.create_task_for_candidate(candidate.id)

    run = await service.run_task(task.id)

    evidence = next(item for item in run.evidence if item.source != "discovery_candidate")
    assert evidence.source_url == "https://example.com/a"
    metadata = cast("dict[str, Any]", evidence.raw_metadata)
    assert metadata["query"] == "来源短剧"
    assert metadata["provider"] == "fixture"


@pytest.mark.asyncio
async def test_research_task_failure_records_failed_status(session: AsyncSession) -> None:
    class TimeoutProvider:
        provider_name = "timeout"

        def search(self, query: str, limit: int) -> list[SearchResult]:
            raise TimeoutError("timeout")

    candidate = await add_candidate(session, "失败短剧")
    service = ResearchService(
        repository=ResearchRepository(session), search_provider=TimeoutProvider()
    )
    task = await service.create_task_for_candidate(candidate.id)

    with pytest.raises(TimeoutError):
        await service.run_task(task.id)

    assert task.status == "FAILED"
    assert task.last_error == "timeout"

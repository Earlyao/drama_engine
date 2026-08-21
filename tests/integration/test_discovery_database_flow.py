"""Database-backed integration tests for hot drama discovery."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.cli.main import (
    candidate_show,
    candidates_list,
    discover_database_backed,
    hot_score_calculate,
    research_queue_list,
    research_queue_show,
)
from drama_engine.db.base import Base
from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)
from drama_engine.db.repositories.discovery import DiscoveryRepository

FIXTURE = Path("tests/fixtures/discovery_candidates.json")


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    """Create an isolated SQLite-backed async database for integration tests."""

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as test_session:
        yield test_session
    await engine.dispose()


async def scalar_count(session: AsyncSession, model: type[object]) -> int:
    """Count persisted rows for a model."""

    value = await session.scalar(select(func.count()).select_from(model))
    return int(value or 0)


@pytest.mark.asyncio
async def test_manual_discovery_persists_candidates(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    assert await scalar_count(session, DramaCandidateRecord) == 7


@pytest.mark.asyncio
async def test_source_signals_persist(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    assert await scalar_count(session, DramaSourceSignalRecord) == 10


@pytest.mark.asyncio
async def test_hot_score_persists(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    assert await scalar_count(session, DramaHotScoreRecord) == 7


@pytest.mark.asyncio
async def test_research_queue_persists(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    assert await scalar_count(session, DramaResearchQueueItemRecord) == 7


@pytest.mark.asyncio
async def test_candidates_list_reads_database(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    await candidates_list(session, priority=None, limit=20)

    output = capsys.readouterr().out
    assert "Candidates:" in output
    assert "测试短剧 A" in output


@pytest.mark.asyncio
async def test_candidate_show_reads_database(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    candidate = (await DiscoveryRepository(session).list_candidates())[0]

    await candidate_show(session, str(candidate.id))

    output = capsys.readouterr().out
    assert "Candidate" in output
    assert str(candidate.id) in output
    assert "Source signals:" in output


@pytest.mark.asyncio
async def test_hot_score_calculate_persists_history(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    repo = DiscoveryRepository(session)
    candidate = (await repo.list_candidates())[0]
    before = len(await repo.list_hot_scores(candidate.id))

    await hot_score_calculate(session, str(candidate.id))

    after = len(await repo.list_hot_scores(candidate.id))
    output = capsys.readouterr().out
    assert after == before + 1
    assert "HotScore recalculated." in output


@pytest.mark.asyncio
async def test_research_queue_list_reads_database(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)

    await research_queue_list(session)

    output = capsys.readouterr().out
    assert "Research Queue" in output
    assert "P1" in output


@pytest.mark.asyncio
async def test_research_queue_show_reads_database(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    item = (await DiscoveryRepository(session).list_queue_items())[0]

    await research_queue_show(session, str(item.id))

    output = capsys.readouterr().out
    assert "Research Queue Item" in output
    assert str(item.id) in output
    assert "HotScore:" in output


@pytest.mark.asyncio
async def test_repeated_discovery_is_idempotent(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    await discover_database_backed("manual", FIXTURE, session)

    assert await scalar_count(session, DramaCandidateRecord) == 7
    assert await scalar_count(session, DramaSourceSignalRecord) == 10
    assert await scalar_count(session, DramaResearchQueueItemRecord) == 7


@pytest.mark.asyncio
async def test_historical_hot_scores_are_preserved(session: AsyncSession) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    repo = DiscoveryRepository(session)
    candidate = (await repo.list_candidates())[0]

    await hot_score_calculate(session, str(candidate.id))
    await hot_score_calculate(session, str(candidate.id))

    assert len(await repo.list_hot_scores(candidate.id)) == 3


@pytest.mark.asyncio
async def test_discovery_run_show_and_candidates_read_current_run(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    run_id = await session.scalar(select(DramaSourceSignalRecord.discovery_run_id).limit(1))
    assert run_id is not None

    from drama_engine.cli.main import discovery_run_candidates, discovery_run_show

    await discovery_run_show(session, str(run_id))
    show_output = capsys.readouterr().out
    assert "Discovery Run" in show_output
    assert "Run candidates:" in show_output

    await discovery_run_candidates(session, str(run_id))
    candidates_output = capsys.readouterr().out
    assert "Discovery Run Candidates" in candidates_output
    assert "测试短剧" in candidates_output


@pytest.mark.asyncio
async def test_discovery_reset_deletes_discovery_data(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await discover_database_backed("manual", FIXTURE, session)
    monkeypatch.setenv("ENVIRONMENT", "development")
    from drama_engine.cli.main import discovery_reset
    from drama_engine.config.settings import get_settings

    get_settings.cache_clear()
    await discovery_reset(session, yes=True)

    assert await scalar_count(session, DramaCandidateRecord) == 0
    assert await scalar_count(session, DramaSourceSignalRecord) == 0
    assert await scalar_count(session, DramaResearchQueueItemRecord) == 0


@pytest.mark.asyncio
async def test_observed_only_web_candidate_is_not_queued(session: AsyncSession) -> None:
    from drama_engine.db.models import DramaResearchQueueItemRecord
    from drama_engine.discovery.search import SearchResult
    from drama_engine.discovery.sources import WebSearchDiscoverySource
    from drama_engine.services.discovery_service import DatabaseDiscoveryService

    class OneResultProvider:
        provider_name = "one-result"

        def search(self, query: str, limit: int) -> list[SearchResult]:
            return [
                SearchResult(
                    title="2026热门短剧推荐",
                    url="https://example.com/reco",
                    snippet="本周推荐短剧《一号狂枭》《乔医生》《家里家外》，暂无播放量或排名。",
                    source="mock-search",
                )
            ]

    source = WebSearchDiscoverySource(search_provider=OneResultProvider(), queries=["短剧"])
    await DatabaseDiscoveryService(repository=DiscoveryRepository(session)).run_source(source)

    assert await scalar_count(session, DramaCandidateRecord) == 3
    assert await scalar_count(session, DramaResearchQueueItemRecord) == 0


@pytest.mark.asyncio
async def test_discovery_audit_queue_cli_reports_precision(
    session: AsyncSession, capsys: pytest.CaptureFixture[str]
) -> None:
    from drama_engine.cli.main import discovery_audit_queue
    from drama_engine.discovery.search import SearchResult
    from drama_engine.discovery.sources import WebSearchDiscoverySource
    from drama_engine.services.discovery_service import DatabaseDiscoveryService

    class RankingProvider:
        provider_name = "ranking"

        def search(self, query: str, limit: int) -> list[SearchResult]:
            return [
                SearchResult(
                    title="短剧排行榜",
                    url="https://example.com/ranking",
                    snippet="| 1 | 一号狂枭 | 都市 | 12142 |",
                    source="mock-search",
                )
            ]

    source = WebSearchDiscoverySource(search_provider=RankingProvider(), queries=["短剧 周榜"])
    await DatabaseDiscoveryService(repository=DiscoveryRepository(session)).run_source(source)

    await discovery_audit_queue(session, limit=100, priority=None, as_json=False)

    output = capsys.readouterr().out
    assert "DISCOVERY QUEUE EVIDENCE AUDIT" in output
    assert "Queue candidates: 1" in output
    assert "precision: 100.00%" in output

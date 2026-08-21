"""End-to-end tests for hardened web discovery candidate pipeline."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.db.base import Base
from drama_engine.db.models import DramaCandidateRecord, SearchResultObservationRecord
from drama_engine.db.repositories.discovery import DiscoveryRepository
from drama_engine.discovery import MockSearchProvider, SearchResult, WebSearchDiscoverySource
from drama_engine.services.discovery_service import DatabaseDiscoveryService

FIXTURE = Path("tests/fixtures/real_search_problem_results.json")


@pytest.fixture()
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as test_session:
        yield test_session
    await engine.dispose()


def provider_from_fixture() -> MockSearchProvider:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    by_query: dict[str, list[SearchResult]] = defaultdict(list)
    for row in data:
        by_query[row["query"]].append(
            SearchResult(
                title=row["title"],
                url=row["url"],
                snippet=row["snippet"],
                source="fixture",
            )
        )
    return MockSearchProvider(dict(by_query))


@pytest.mark.asyncio
async def test_web_discovery_end_to_end_precision_and_idempotency(
    session: AsyncSession,
) -> None:
    provider = provider_from_fixture()
    source = WebSearchDiscoverySource(
        search_provider=provider,
        queries=["2026 热播短剧", "短剧 周榜", "短剧 热度排行", "红果 热播短剧"],
        limit=20,
    )
    service = DatabaseDiscoveryService(repository=DiscoveryRepository(session))

    first = await service.run_source(source)
    await session.commit()
    second = await service.run_source(
        WebSearchDiscoverySource(
            search_provider=provider_from_fixture(),
            queries=["2026 热播短剧", "短剧 周榜", "短剧 热度排行", "红果 热播短剧"],
            limit=20,
        )
    )
    await session.commit()

    candidates = list(await session.scalars(select(DramaCandidateRecord)))
    titles = {candidate.normalized_title for candidate in candidates}
    forbidden = {
        "爱奇艺",
        "风云榜",
        "2025红果短剧排名",
        "6月01日-6月07日",
        "免费短剧全集无广告",
        "奇幻",
        "下载和播放量",
        "榜（热度值为选定期间创意热度的总和，不代表收入）",
    }

    assert "好一个乖乖女" in titles
    assert "家里家外" in titles
    assert "八零媳妇富农家" in titles
    assert titles.isdisjoint(forbidden)
    assert len([title for title in titles if title == "家里家外"]) == 1
    assert first.raw_results == 13
    assert first.type_counts["DRAMA"] >= 3
    assert second.unique_dramas == first.unique_dramas
    assert await session.scalar(select(func.count()).select_from(DramaCandidateRecord)) == len(
        candidates
    )
    observation_count = await session.scalar(
        select(func.count()).select_from(SearchResultObservationRecord)
    )
    assert observation_count is not None
    assert observation_count >= 26

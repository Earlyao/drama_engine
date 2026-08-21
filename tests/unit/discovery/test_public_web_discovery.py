"""Tests for TASK-010A public web discovery."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from drama_engine.cli.main import CLIError, _build_web_source, discover_database_backed
from drama_engine.config.settings import get_settings
from drama_engine.db.base import Base
from drama_engine.db.models import DramaCandidateRecord, DramaSourceSignalRecord
from drama_engine.discovery import (
    DramaCandidateExtractor,
    MockSearchProvider,
    SearchProvider,
    SearchResult,
)
from drama_engine.discovery.web_extractor import confidence_for_evidence_score
from drama_engine.schemas.discovery import EvidenceConfidence, ScoreStatus


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    get_settings.cache_clear()


def test_search_provider_interface() -> None:
    provider: SearchProvider = MockSearchProvider()

    results = provider.search("2026 热播短剧", 10)

    assert provider.provider_name == "mock"
    assert results
    assert all(isinstance(result, SearchResult) for result in results)


def test_mock_provider_is_deterministic() -> None:
    provider = MockSearchProvider()

    first = provider.search("2026 热播短剧", 1)
    second = provider.search("2026 热播短剧", 1)

    assert first == second
    assert provider.calls == [("2026 热播短剧", 1), ("2026 热播短剧", 1)]


def test_candidate_extraction_and_title_normalization() -> None:
    provider = MockSearchProvider()
    results_by_query = {
        "2026 热播短剧": provider.search("2026 热播短剧", 10),
        "2026 热门短剧": provider.search("2026 热门短剧", 10),
    }

    extracted = DramaCandidateExtractor().extract(results_by_query=results_by_query)
    titles = {item.candidate.normalized_title for item in extracted}

    assert "星河逆袭" in titles
    assert "月光协议" in titles
    assert all("电影市场观察" not in item.candidate.title for item in extracted)


def test_evidence_preservation() -> None:
    provider = MockSearchProvider()
    extracted = DramaCandidateExtractor().extract(
        results_by_query={"2026 热播短剧": provider.search("2026 热播短剧", 10)}
    )
    signal = next(item.signal for item in extracted if item.signal.drama_title == "星河逆袭")

    assert signal.discovery_query == "2026 热播短剧"
    assert signal.snippet is not None and "播放量" in signal.snippet
    assert signal.provider == "mock-search"
    assert "result_title" in signal.raw_metadata


def test_evidence_score_and_confidence_classification() -> None:
    provider = MockSearchProvider()
    extracted = DramaCandidateExtractor().extract(
        results_by_query={
            "2026 热播短剧": provider.search("2026 热播短剧", 10),
            "2026 热门短剧": provider.search("2026 热门短剧", 10),
        }
    )
    star_scores = [
        item.signal.evidence_score
        for item in extracted
        if item.candidate.normalized_title == "星河逆袭"
    ]

    assert max(score for score in star_scores if score is not None) >= 80
    assert confidence_for_evidence_score(80) is EvidenceConfidence.HIGH
    assert confidence_for_evidence_score(50) is EvidenceConfidence.MEDIUM
    assert confidence_for_evidence_score(49) is EvidenceConfidence.LOW


def test_multiple_query_and_domain_detection_boosts_evidence() -> None:
    provider = MockSearchProvider()
    extracted = DramaCandidateExtractor().extract(
        results_by_query={
            "2026 热播短剧": provider.search("2026 热播短剧", 10),
            "2026 热门短剧": provider.search("2026 热门短剧", 10),
        }
    )
    star_items = [item for item in extracted if item.candidate.normalized_title == "星河逆袭"]

    assert len({item.signal.discovery_query for item in star_items}) > 1
    assert len({str(item.signal.source_url).split("/")[2] for item in star_items}) > 1
    assert any((item.signal.evidence_score or 0) >= 90 for item in star_items)


def test_insufficient_hot_score_data_is_marked() -> None:
    result = SearchResult(
        title="热门短剧《微光来信》讨论",
        url="https://blog.example.com/light",
        snippet="本周有观众讨论热门短剧《微光来信》，但没有披露播放量或排名。",
        source="mock-search",
    )
    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 周榜": [result]})

    signal = extracted[0].signal
    assert signal.views is None
    assert signal.rank is None


def test_no_provider_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "")
    get_settings.cache_clear()

    with pytest.raises(CLIError, match="SearchProvider"):
        _build_web_source(queries=["2026 热播短剧"], limit=5)


@pytest.mark.asyncio
async def test_cli_web_discovery_with_mock_provider(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "mock")
    get_settings.cache_clear()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        await discover_database_backed("web", Path("unused.json"), session, ["2026 热播短剧"], 10)
        candidate_count = await session.scalar(
            select(func.count()).select_from(DramaCandidateRecord)
        )
        signal_count = await session.scalar(
            select(func.count()).select_from(DramaSourceSignalRecord)
        )
        score_status = await session.scalar(select(DramaCandidateRecord.score_status).limit(1))

    await engine.dispose()
    output = capsys.readouterr().out
    assert "Discovery completed." in output
    assert int(candidate_count or 0) >= 1
    assert int(signal_count or 0) >= 1
    assert score_status in {ScoreStatus.MEASURED.value, ScoreStatus.INSUFFICIENT_DATA.value}


def test_extractor_handles_realistic_unquoted_and_list_results() -> None:
    results = [
        SearchResult(
            title="深情诱引短剧全集免费在线观看 - 红果短剧",
            url="https://example.com/play/deep-love",
            snippet="热播短剧深情诱引全集上线，当前热度上升。",
            source="mock-search",
        ),
        SearchResult(
            title="2026短剧周榜盘点",
            url="https://example.com/ranking/week",
            snippet="本周短剧推荐：逆袭人生、她从火光中走来、月光协议。",
            source="mock-search",
        ),
    ]

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 周榜": results})
    titles = {item.candidate.normalized_title for item in extracted}

    assert "深情诱引" in titles
    assert "逆袭人生" in titles
    assert "她从火光中走来" in titles
    assert "月光协议" in titles


def test_extractor_filters_noise_from_real_tavily_ranking_snippets() -> None:
    results = [
        SearchResult(
            title="短剧排行榜｜周榜热播指数 TOP50 | 短剧工程",
            url="https://www.duanjugongcheng.com/cn/bangdan",
            snippet=(
                "| 排名 | 短剧名称 | 题材 | 本周热播指数 | 累计指数 |\n"
                "| 1 | 盛夏来信新 上架 2026-06-15 | 都市爱情 | 12142 | 12142 |\n"
                "| 2 | 以爱为家第二季 上架 2026-06-12 | 家庭伦理 | 10746 | 17067 |"
            ),
            source="tavily",
        ),
        SearchResult(
            title="短剧排行榜",
            url="https://www.cnr.cn/wjzg/wjzgydd/toplist.html",
            snippet=(
                "返回\n短剧周榜\n排名\n名称\n播放量\n平台方\n"
                "八零喜事多，冷面硬汉宠上天\n628038317\n抖音\n"
                "七零打猎，我让野猪排队撞树\n533066134\n抖音\n"
            ),
            source="tavily",
        ),
    ]

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 周榜": results})
    titles = {item.candidate.normalized_title for item in extracted}

    assert "盛夏来信新" in titles
    assert "以爱为家第二季" in titles
    assert "八零喜事多，冷面硬汉宠上天" in titles
    assert "七零打猎，我让野猪排队撞树" in titles
    assert "排名" not in titles
    assert "名称" not in titles
    assert "平台方" not in titles
    assert all("剧场" not in title for title in titles)

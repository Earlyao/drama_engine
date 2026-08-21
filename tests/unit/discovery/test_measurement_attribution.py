"""Tests for HotScore measurement semantics and popularity attribution."""

from __future__ import annotations

from uuid import uuid4

from drama_engine.discovery.scoring import HotScoreCalculator
from drama_engine.discovery.search import SearchResult
from drama_engine.discovery.web_extractor import DramaCandidateExtractor
from drama_engine.schemas.discovery import MeasurementType, ScoreStatus


def test_page_level_views_not_copied_to_multiple_candidates() -> None:
    result = SearchResult(
        title="一口气看完三部爆款短剧，每部突破10亿次播放",
        url="https://example.com/video",
        snippet="短剧《一号狂枭》《乔医生》《家里家外》都被提到，本页面播放量突破10亿。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 热度排行": [result]})

    assert len(extracted) == 3
    assert {item.signal.drama_title for item in extracted} == {"一号狂枭", "乔医生", "家里家外"}
    assert all(item.signal.views is None for item in extracted)
    assert all(
        item.signal.measurement_type is MeasurementType.CONTEXT_MEASURED for item in extracted
    )
    assert all(item.signal.popularity_attribution is None for item in extracted)
    score = HotScoreCalculator().calculate(
        drama_id=uuid4(),
        signals=[item.signal for item in extracted if item.signal.drama_title == "一号狂枭"],
    )
    assert score.score_status is ScoreStatus.CONTEXT_MEASURED
    assert score.absolute_popularity_score == 0


def test_ranking_table_row_gets_candidate_specific_rank_and_views() -> None:
    result = SearchResult(
        title="短剧排行榜",
        url="https://example.com/ranking",
        snippet=(
            "| 排名 | 名称 | 类型 | 播放量 |\n"
            "| 1 | 一号狂枭 | 都市 | 1000000 |\n"
            "| 2 | 乔医生 | 甜宠 | 500000 |\n"
            "| 3 | 家里家外 | 逆袭 | 250000 |"
        ),
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 周榜": [result]})
    by_title = {item.signal.drama_title: item.signal for item in extracted}

    assert by_title["一号狂枭"].rank == 1
    assert by_title["一号狂枭"].views == 1_000_000
    assert by_title["乔医生"].rank == 2
    assert by_title["乔医生"].views == 500_000
    assert all(
        signal.measurement_type is MeasurementType.DIRECT_MEASURED for signal in by_title.values()
    )


def test_extraction_method_weight_ordering() -> None:
    headline = SearchResult(
        title="短剧推荐：《一号狂枭》",
        url="https://example.com/a",
        snippet="短剧《一号狂枭》热播。",
        source="mock-search",
    )
    body = SearchResult(
        title="短剧周榜盘点",
        url="https://example.com/b",
        snippet="本周短剧推荐：一号狂枭、乔医生、家里家外。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧": [headline, body]})
    weights = {item.signal.extraction_method: item.signal.extraction_weight for item in extracted}

    pattern_weight = weights["pattern"]
    list_weight = weights["list_marker"]
    assert pattern_weight is not None
    assert list_weight is not None
    assert pattern_weight > list_weight


def test_insufficient_data_score_does_not_look_measured() -> None:
    result = SearchResult(
        title="短剧推荐：《一号狂枭》",
        url="https://example.com/a",
        snippet="短剧《一号狂枭》热播但没有任何播放量或排名。",
        source="mock-search",
    )
    signal = DramaCandidateExtractor().extract(results_by_query={"短剧": [result]})[0].signal
    score = HotScoreCalculator().calculate(drama_id=uuid4(), signals=[signal])

    assert signal.measurement_type is MeasurementType.ESTIMATED
    assert score.score_status is ScoreStatus.ESTIMATED
    assert score.absolute_popularity_score == 0


def test_article_rank_mentions_do_not_make_pattern_titles_direct_measured() -> None:
    result = SearchResult(
        title="短剧持续升温！红果热榜第一当之无愧",
        url="https://example.com/article",
        snippet=(
            "最新一期红果热榜新鲜出炉，榜单大洗牌！"
            "短剧《请君入我怀》稳居榜首，热度高达6748W。"
            "紧随其后的是《无上魔尊》，排在第二位；"
            "而排名第三的是《好一个乖乖女》。"
        ),
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 热榜": [result]})
    by_title = {item.signal.drama_title: item.signal for item in extracted}

    assert by_title["请君入我怀"].measurement_type is MeasurementType.ESTIMATED
    assert by_title["请君入我怀"].rank is None
    assert by_title["无上魔尊"].measurement_type is MeasurementType.ESTIMATED
    assert by_title["无上魔尊"].rank is None
    assert by_title["好一个乖乖女"].measurement_type is MeasurementType.ESTIMATED
    assert by_title["好一个乖乖女"].rank is None


def test_page_level_rank_does_not_leak_to_unbound_pattern_titles() -> None:
    result = SearchResult(
        title="热播榜排名前8部出圈短剧，红果占3部！",
        url="https://example.com/article",
        snippet=(
            "红果短剧凭借《一号狂枭》《督军如此多娇》《乔医生》三部爽剧出圈。"
            "短剧热播榜：红果、优酷领跑，前八占五席。"
        ),
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 热榜": [result]})

    assert {item.signal.drama_title for item in extracted} == {"一号狂枭", "督军如此多娇", "乔医生"}
    assert all(item.signal.rank is None for item in extracted)
    assert all(item.signal.views is None for item in extracted)
    assert all(item.signal.measurement_type is MeasurementType.ESTIMATED for item in extracted)


def test_title_bound_metric_can_be_direct_measured() -> None:
    result = SearchResult(
        title="《好一个乖乖女》播放量突破1.2亿",
        url="https://example.com/news",
        snippet="短剧《好一个乖乖女》播放量突破1.2亿，热度持续上升。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 热度": [result]})
    signal = extracted[0].signal

    assert signal.drama_title == "好一个乖乖女"
    assert signal.extraction_method == "headline_direct"
    assert signal.views == 120_000_000
    assert signal.measurement_type is MeasurementType.DIRECT_MEASURED

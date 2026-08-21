"""Tests for candidate quality and Chinese canonicalization."""

from __future__ import annotations

from drama_engine.discovery.normalizer import DramaNormalizer
from drama_engine.discovery.quality import CandidateQualityScorer
from drama_engine.discovery.search import SearchResult
from drama_engine.discovery.web_extractor import DramaCandidateExtractor


def test_simplified_traditional_canonicalization() -> None:
    normalizer = DramaNormalizer()

    assert normalizer.normalize_title("家裏家外") == "家里家外"
    assert normalizer.normalize_title("好一個乖乖女") == "好一个乖乖女"
    assert normalizer.normalize_title("家裏家外") == normalizer.normalize_title("家里家外")
    assert normalizer.normalize_title("好一個乖乖女") == normalizer.normalize_title("好一个乖乖女")


def test_article_title_extraction_and_raw_title_preservation() -> None:
    result = SearchResult(
        title="2026热门短剧推荐：《好一個乖乖女》全集免费观看",
        url="https://example.com/article",
        snippet="盘点2026年最火短剧，好一個乖乖女热度上升。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"热门短剧": [result]})

    assert extracted[0].candidate.raw_title == result.title
    assert extracted[0].candidate.canonical_title == "好一个乖乖女"
    assert extracted[0].candidate.normalized_title == "好一个乖乖女"


def test_seo_suffix_removal() -> None:
    normalizer = DramaNormalizer()

    assert normalizer.normalize_title("测试短剧全集免费观看") == "测试短剧"


def test_long_legitimate_drama_title_survives() -> None:
    scorer = CandidateQualityScorer()
    title = "穿书后女配才是五个哥哥的真团宠"

    quality = scorer.score(
        raw_title=f"《{title}》", candidate_title=title, source_url="https://example.com"
    )

    assert quality.score >= 50


def test_obvious_editorial_sentence_is_low_quality() -> None:
    scorer = CandidateQualityScorer()
    title = "设局反击将父权规训给碾得粉碎本来短剧的节奏就很快"

    quality = scorer.score(raw_title=title, candidate_title=title, source_url="https://example.com")

    assert quality.score < 50


def test_punctuation_heavy_title_is_penalized() -> None:
    scorer = CandidateQualityScorer()

    quality = scorer.score(
        raw_title="标题", candidate_title="她来了，哭了，赢了！", source_url="https://example.com"
    )

    assert quality.score < 50


def test_empty_invalid_title_scores_zero() -> None:
    scorer = CandidateQualityScorer()

    assert (
        scorer.score(raw_title="", candidate_title="   ", source_url="https://example.com").score
        == 0
    )


def test_duplicate_traditional_simplified_extraction_merges() -> None:
    results = [
        SearchResult(
            title="短剧推荐：《家裏家外》",
            url="https://example.com/a",
            snippet="家裏家外本周热播。",
            source="mock-search",
        ),
        SearchResult(
            title="短剧推荐：《家里家外》",
            url="https://example.org/b",
            snippet="家里家外热度上升。",
            source="mock-search",
        ),
    ]

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧推荐": results})
    titles = {item.candidate.canonical_title for item in extracted}

    assert titles == {"家里家外"}
    assert len(extracted) == 2

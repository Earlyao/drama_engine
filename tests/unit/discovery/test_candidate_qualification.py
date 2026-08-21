"""Regression tests for search-result qualification precision."""

from __future__ import annotations

from drama_engine.discovery.search import SearchResult
from drama_engine.discovery.web_extractor import DramaCandidateExtractor
from drama_engine.schemas.discovery import SearchResultType

DRAMA_TITLES = [
    "一号狂枭",
    "乔医生",
    "他与爱神同时降临",
    "伪名媛混圈手册",
    "余生无你皆荒年",
    "好一个乖乖女",
    "不做菟丝花后我光芒万丈",
    "不好意思，我修仙的",
    "亲爱的儿子，不要自责",
]

NON_DRAMA_TITLES = [
    ("爱奇艺", SearchResultType.PLATFORM),
    ("风云榜", SearchResultType.RANKING),
    ("2025红果短剧排名", SearchResultType.RANKING),
    ("6月01日-6月07日", SearchResultType.DATE_RANGE),
    ("6月08日-6月14日", SearchResultType.DATE_RANGE),
    ("免费短剧全集无广告", SearchResultType.NAVIGATION),
    ("奇幻", SearchResultType.GENRE),
    ("年代", SearchResultType.GENRE),
    ("乖乖女第二，夫人专治不服第七", SearchResultType.ARTICLE),
]


def test_required_drama_titles_qualify_as_drama() -> None:
    results = [
        SearchResult(
            title=f"短剧推荐：《{title}》",
            url="https://example.com/drama",
            snippet=f"短剧《{title}》本周热播。",
            source="mock-search",
        )
        for title in DRAMA_TITLES
    ]

    extractor = DramaCandidateExtractor()
    extracted = extractor.extract(results_by_query={"短剧推荐": results})
    titles = {item.candidate.canonical_title for item in extracted}

    assert set(DRAMA_TITLES).issubset(titles)
    assert all(
        obs.qualification.result_type is SearchResultType.DRAMA for obs in extractor.observations
    )


def test_required_non_drama_titles_do_not_create_candidates() -> None:
    results = [
        SearchResult(
            title=title,
            url="https://example.com/page",
            snippet=f"{title} 短剧相关页面。",
            source="mock-search",
        )
        for title, _ in NON_DRAMA_TITLES
    ]

    extractor = DramaCandidateExtractor()
    extracted = extractor.extract(results_by_query={"短剧": results})
    observed_types = {
        obs.result.title: obs.qualification.result_type for obs in extractor.observations
    }

    assert extracted == []
    for title, expected_type in NON_DRAMA_TITLES:
        assert observed_types[title] is expected_type


def test_editorial_sentence_is_unknown_or_article() -> None:
    title = "设局反击将父权规训给碾得粉碎本来短剧的节奏就很快"
    extractor = DramaCandidateExtractor()

    extracted = extractor.extract(
        results_by_query={
            "短剧": [
                SearchResult(
                    title=title,
                    url="https://example.com/article",
                    snippet="这是一段剧情评论和观后感。",
                    source="mock-search",
                )
            ]
        }
    )

    assert extracted == []
    assert extractor.observations[0].qualification.result_type in {
        SearchResultType.ARTICLE,
        SearchResultType.UNKNOWN,
    }

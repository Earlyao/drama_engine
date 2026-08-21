"""Tests for discovery queue evidence audit and eligibility semantics."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)
from drama_engine.discovery.audit import (
    QueuedCandidateEvidenceBundle,
    audit_candidate,
    audit_queue_candidates,
    is_queue_eligible_signal,
)
from drama_engine.discovery.search import SearchResult
from drama_engine.discovery.web_extractor import DramaCandidateExtractor
from drama_engine.schemas.discovery import MeasurementType


def test_article_mention_page_rank_is_not_queue_eligible() -> None:
    result = SearchResult(
        title="2026热门短剧排行榜第一",
        url="https://example.com/article",
        snippet="文章提到《一号狂枭》《乔医生》《家里家外》，但没有逐行排名或播放量。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧": [result]})

    assert {item.signal.drama_title for item in extracted} == {"一号狂枭", "乔医生", "家里家外"}
    measurement_types = [item.signal.measurement_type for item in extracted]
    assert all(kind is not MeasurementType.DIRECT_MEASURED for kind in measurement_types)


def test_candidate_specific_table_row_is_queue_eligible() -> None:
    signal = signal_record(
        method="table_row", measurement_type="DIRECT_MEASURED", rank=1, views=12142
    )

    assert is_queue_eligible_signal(signal)


def test_candidate_specific_headline_metric_is_direct_and_queue_eligible() -> None:
    result = SearchResult(
        title="《一号狂枭》播放量12142万",
        url="https://example.com/news",
        snippet="短剧《一号狂枭》播放量12142万。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧": [result]})
    signal = extracted[0].signal
    record = signal_record(
        method=signal.extraction_method or "",
        measurement_type=signal.measurement_type.value,
        views=signal.views,
    )

    assert signal.extraction_method == "headline_direct"
    assert signal.measurement_type is MeasurementType.DIRECT_MEASURED
    assert is_queue_eligible_signal(record)


def test_mention_without_metric_is_not_queue_eligible() -> None:
    result = SearchResult(
        title="短剧推荐：《一号狂枭》",
        url="https://example.com/article",
        snippet="文章提到短剧《一号狂枭》，但没有候选级播放量或排名。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧": [result]})
    signal = extracted[0].signal

    assert signal.measurement_type is MeasurementType.ESTIMATED


def test_multiple_ranked_table_rows_do_not_leak() -> None:
    result = SearchResult(
        title="短剧排行榜",
        url="https://example.com/ranking",
        snippet=(
            "| 1 | 一号狂枭 | 都市 | 12142 |\n"
            "| 2 | 乔医生 | 甜宠 | 10746 |\n"
            "| 3 | 家里家外 | 逆袭 | 10230 |"
        ),
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧 周榜": [result]})
    by_title = {item.signal.drama_title: item.signal for item in extracted}

    assert by_title["一号狂枭"].rank == 1
    assert by_title["乔医生"].rank == 2
    assert by_title["家里家外"].rank == 3
    assert by_title["一号狂枭"].views == 12142
    assert by_title["乔医生"].views == 10746
    assert by_title["家里家外"].views == 10230


def test_page_level_views_are_not_queue_eligible_for_mentions() -> None:
    result = SearchResult(
        title="一口气看完多部短剧，页面播放量10亿",
        url="https://example.com/video",
        snippet="短剧《一号狂枭》《乔医生》《家里家外》都被提到，本页面播放量突破10亿。",
        source="mock-search",
    )

    extracted = DramaCandidateExtractor().extract(results_by_query={"短剧": [result]})

    assert all(item.signal.views is None for item in extracted)
    assert all(
        item.signal.measurement_type is MeasurementType.CONTEXT_MEASURED for item in extracted
    )


def test_audit_identifies_invalid_queued_pattern_rank() -> None:
    bundle = bundle_for_signal(
        signal_record(method="pattern", measurement_type="DIRECT_MEASURED", rank=1)
    )

    audit = audit_queue_candidates([bundle])

    assert audit.valid_count == 0
    assert audit.invalid_count == 1
    assert audit.fake_rank_leakage
    assert audit.historical_2802_cases


def test_audit_accepts_table_row_candidate() -> None:
    bundle = bundle_for_signal(
        signal_record(method="table_row", measurement_type="DIRECT_MEASURED", rank=1, views=12142)
    )

    result = audit_candidate(bundle)

    assert result.queue_eligible
    assert result.evidence_quality == "STRONG"
    assert result.ranking_attribution == "ACCEPTED"


def signal_record(
    *,
    method: str,
    measurement_type: str,
    rank: int | None = None,
    views: int | None = None,
) -> DramaSourceSignalRecord:
    return DramaSourceSignalRecord(
        candidate_id=uuid4(),
        drama_title="一号狂枭",
        source="mock",
        source_url="https://example.com/a",
        rank=rank,
        views=views,
        observed_at=datetime.now(timezone.utc),
        raw_metadata={"result_title": "source title"},
        extraction_method=method,
        extraction_weight=95 if method == "table_row" else 60,
        measurement_type=measurement_type,
        popularity_value=views or rank,
        popularity_attribution="ACCEPTED" if measurement_type == "DIRECT_MEASURED" else None,
        popularity_reason=f"candidate-specific metric via {method}",
    )


def bundle_for_signal(signal: DramaSourceSignalRecord) -> QueuedCandidateEvidenceBundle:
    candidate_id = signal.candidate_id
    candidate = DramaCandidateRecord(
        id=candidate_id,
        title="一号狂枭",
        normalized_title="一号狂枭",
        canonical_title="一号狂枭",
        source="mock",
        source_url="https://example.com/a",
        discovered_at=datetime.now(timezone.utc),
        candidate_metadata={},
    )
    queue_item = DramaResearchQueueItemRecord(
        drama_id=candidate_id,
        priority="P3",
        status="QUEUED",
        reason="test",
    )
    score = DramaHotScoreRecord(
        drama_id=candidate_id,
        absolute_popularity_score=0,
        growth_score=0,
        ranking_score=100,
        freshness_score=0,
        cross_platform_score=0,
        discussion_score=0,
        hot_score=Decimal("28.02"),
        algorithm_version="test",
        calculated_at=datetime.now(timezone.utc),
        score_status=signal.measurement_type,
    )
    return QueuedCandidateEvidenceBundle(
        candidate=candidate,
        queue_item=queue_item,
        latest_score=score,
        signals=[signal],
    )

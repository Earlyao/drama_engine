"""Tests for TASK-009 hot drama discovery."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from drama_engine.config.settings import Settings
from drama_engine.db.base import Base
from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)
from drama_engine.discovery import (
    DouyinDiscoverySource,
    DramaNormalizer,
    HotScoreCalculator,
    ManualDiscoverySource,
    MockSearchProvider,
    RedNoteDiscoverySource,
    WebSearchDiscoverySource,
    run_discovery_source,
)
from drama_engine.schemas.discovery import DramaHotScore, QueuePriority, ResearchQueueStatus
from drama_engine.services.discovery_service import DiscoveryAgent, ResearchQueueService

FIXTURE = Path("tests/fixtures/discovery_candidates.json")


def load_source() -> ManualDiscoverySource:
    return ManualDiscoverySource.from_json_file(FIXTURE)


def test_title_normalization() -> None:
    normalizer = DramaNormalizer()

    titles = ["《测试短剧》", "测试短剧", "测试短剧（全集）", "测试短剧 完整版"]

    assert {normalizer.normalize_title(title) for title in titles} == {"测试短剧"}


def test_manual_discovery_and_duplicate_detection() -> None:
    source = load_source()
    candidates = source.discover()

    assert len(candidates) == 10
    assert len({candidate.normalized_title for candidate in candidates}) == 7
    assert candidates[0].normalized_title == "测试短剧 A"


def test_source_evidence_persistence_models_exist() -> None:
    assert "drama_candidates" in Base.metadata.tables
    assert "drama_source_signals" in Base.metadata.tables
    assert "drama_hot_scores" in Base.metadata.tables
    assert "drama_research_queue" in Base.metadata.tables
    assert DramaSourceSignalRecord.__table__.c.raw_metadata is not None
    assert DramaCandidateRecord.__table__.c.normalized_title is not None
    assert DramaHotScoreRecord.__table__.c.hot_score is not None
    assert DramaResearchQueueItemRecord.__table__.c.priority is not None


def test_hot_score_calculation_and_weighting() -> None:
    signals = [signal for signal in load_source().collect_signals() if "A" in signal.drama_title]
    score = HotScoreCalculator().calculate(drama_id=uuid4(), signals=signals)
    expected = round(
        0.45 * score.absolute_popularity_score
        + 0.25 * score.ranking_score
        + 0.10 * score.discussion_score
        + 0.10 * score.freshness_score
        + 0.05 * score.cross_platform_score
        + 0.05 * (score.evidence_score or 0),
        2,
    )

    assert score.hot_score == expected
    assert 0 <= score.hot_score <= 100


def test_cross_platform_score() -> None:
    signals = [signal for signal in load_source().collect_signals() if "A" in signal.drama_title]

    score = HotScoreCalculator().calculate(drama_id=uuid4(), signals=signals)

    assert score.cross_platform_score == 100.0


def test_priority_thresholds() -> None:
    settings = Settings(
        HOT_SCORE_P0_THRESHOLD=90,
        HOT_SCORE_P1_THRESHOLD=80,
        HOT_SCORE_P2_THRESHOLD=70,
    )

    assert HotScoreCalculator.priority_for_score(90, settings) is QueuePriority.P0
    assert HotScoreCalculator.priority_for_score(80, settings) is QueuePriority.P1
    assert HotScoreCalculator.priority_for_score(70, settings) is QueuePriority.P2
    assert HotScoreCalculator.priority_for_score(69.99, settings) is QueuePriority.P3


def test_queue_deduplication_and_priority_update() -> None:
    service = ResearchQueueService()
    drama_id = uuid4()
    now = datetime.now(timezone.utc)
    first = DramaHotScore(
        drama_id=drama_id,
        absolute_popularity_score=80,
        growth_score=80,
        ranking_score=80,
        freshness_score=80,
        cross_platform_score=80,
        discussion_score=80,
        hot_score=80,
        algorithm_version="test",
        calculated_at=now,
    )
    second = first.model_copy(update={"hot_score": 95, "calculated_at": now})

    service.enqueue_or_update(first, QueuePriority.P1)
    updated = service.enqueue_or_update(second, QueuePriority.P0)

    assert len(service.list_queue_items()) == 1
    assert updated.priority is QueuePriority.P0
    assert updated.status is ResearchQueueStatus.QUEUED


def test_historical_score_preservation_is_external_to_queue() -> None:
    drama_id = uuid4()
    source = load_source()
    signals = source.collect_signals()[:2]
    calculator = HotScoreCalculator()

    scores = [calculator.calculate(drama_id=drama_id, signals=signals[:1])]
    scores.append(calculator.calculate(drama_id=drama_id, signals=signals))

    assert len(scores) == 2
    assert all(score.drama_id == drama_id for score in scores)


def test_discovery_agent_processes_fixture() -> None:
    source = load_source()
    candidates = source.discover()
    signals = source.collect_signals()
    drama_ids = {candidate.normalized_title: uuid4() for candidate in candidates}

    result = DiscoveryAgent().process(candidates, signals, drama_ids)

    assert result.candidates_discovered == 10
    assert result.unique_dramas == 7
    assert result.duplicates_merged == 3
    assert result.scores
    assert result.queue_items


def test_source_adapter_interface_and_extension_points() -> None:
    source = load_source()
    candidates, summary = run_discovery_source(source)

    assert candidates
    assert summary.candidate_count == len(candidates)
    assert summary.error_count == 0
    assert (
        WebSearchDiscoverySource(
            search_provider=MockSearchProvider(results_by_query={}), queries=["empty"]
        ).discover()
        == []
    )
    assert RedNoteDiscoverySource().collect_signals() == []
    assert DouyinDiscoverySource().collect_signals() == []


def test_fixture_has_required_test_data() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))

    assert len(data) >= 10
    assert any("全集" in record["title"] for record in data)
    assert len({record["source"] for record in data}) >= 3

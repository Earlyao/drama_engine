"""Services for hot drama discovery and research queue management."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol
from uuid import UUID, uuid4

from drama_engine.config.settings import Settings, get_settings
from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)
from drama_engine.db.repositories.discovery import DiscoveryRepository
from drama_engine.discovery.normalizer import DramaNormalizer
from drama_engine.discovery.scoring import HotScoreCalculator
from drama_engine.discovery.sources import DiscoverySource
from drama_engine.schemas.discovery import (
    DramaCandidate,
    DramaHotScore,
    DramaResearchQueueItem,
    DramaSourceSignal,
    EvidenceConfidence,
    MeasurementType,
    QueuePriority,
    ResearchQueueStatus,
)


class ResearchQueueRepository(Protocol):
    """Repository interface used by ResearchQueueService."""

    def get_queue_item(self, drama_id: UUID) -> DramaResearchQueueItem | None: ...

    def save_queue_item(self, item: DramaResearchQueueItem) -> DramaResearchQueueItem: ...

    def list_queue_items(self) -> list[DramaResearchQueueItem]: ...


@dataclass(frozen=True)
class DiscoveryProcessingResult:
    """Summary of deterministic discovery processing."""

    candidates_discovered: int
    unique_dramas: int
    duplicates_merged: int
    scores: list[DramaHotScore]
    queue_items: list[DramaResearchQueueItem]


class InMemoryResearchQueueRepository:
    """Small in-memory queue repository for local/testing workflows."""

    def __init__(self) -> None:
        self._items: dict[UUID, DramaResearchQueueItem] = {}

    def get_queue_item(self, drama_id: UUID) -> DramaResearchQueueItem | None:
        return self._items.get(drama_id)

    def save_queue_item(self, item: DramaResearchQueueItem) -> DramaResearchQueueItem:
        self._items[item.drama_id] = item
        return item

    def list_queue_items(self) -> list[DramaResearchQueueItem]:
        return list(self._items.values())


class ResearchQueueService:
    """Create and update research queue items without duplicating dramas."""

    def __init__(self, repository: ResearchQueueRepository | None = None) -> None:
        self._repository = repository or InMemoryResearchQueueRepository()

    def enqueue_or_update(
        self, score: DramaHotScore, priority: QueuePriority
    ) -> DramaResearchQueueItem:
        """Create a queue item or update priority while preserving score history externally."""

        existing = self._repository.get_queue_item(score.drama_id)
        reason = f"HotScore {score.hot_score:.2f} using {score.algorithm_version}"
        if existing is not None:
            item = existing.model_copy(update={"priority": priority, "reason": reason})
            return self._repository.save_queue_item(item)
        item = DramaResearchQueueItem(
            drama_id=score.drama_id,
            priority=priority,
            status=ResearchQueueStatus.QUEUED,
            reason=reason,
            created_at=score.calculated_at,
        )
        return self._repository.save_queue_item(item)

    def list_queue_items(self) -> list[DramaResearchQueueItem]:
        """Return queue items."""

        return self._repository.list_queue_items()


class DiscoveryAgent:
    """Normalize candidates, group evidence, score dramas, and queue research items."""

    def __init__(
        self,
        *,
        normalizer: DramaNormalizer | None = None,
        scorer: HotScoreCalculator | None = None,
        queue_service: ResearchQueueService | None = None,
    ) -> None:
        self._normalizer = normalizer or DramaNormalizer()
        self._scorer = scorer or HotScoreCalculator()
        self._queue_service = queue_service or ResearchQueueService()

    def process(
        self,
        candidates: list[DramaCandidate],
        signals: list[DramaSourceSignal],
        drama_ids: dict[str, UUID],
    ) -> DiscoveryProcessingResult:
        """Process discovered candidates and preserved source signals."""

        normalized_titles = [
            self._normalizer.normalize_title(candidate.title) for candidate in candidates
        ]
        unique_titles = set(normalized_titles)
        grouped_signals: dict[str, list[DramaSourceSignal]] = defaultdict(list)
        for signal in signals:
            grouped_signals[self._normalizer.normalize_title(signal.drama_title)].append(signal)

        scores: list[DramaHotScore] = []
        queue_items: list[DramaResearchQueueItem] = []
        for normalized_title in sorted(unique_titles):
            evidence = grouped_signals.get(normalized_title, [])
            if not evidence:
                continue
            drama_id = drama_ids[normalized_title]
            score = self._scorer.calculate(drama_id=drama_id, signals=evidence)
            priority = self._scorer.priority_for_score(score.hot_score)
            scores.append(score)
            if score.score_status.value != "DIRECT_MEASURED":
                continue
            queue_items.append(self._queue_service.enqueue_or_update(score, priority))

        return DiscoveryProcessingResult(
            candidates_discovered=len(candidates),
            unique_dramas=len(unique_titles),
            duplicates_merged=len(candidates) - len(unique_titles),
            scores=scores,
            queue_items=queue_items,
        )


@dataclass(frozen=True)
class PersistedDiscoveryResult:
    """Database-backed discovery processing summary."""

    run_id: UUID
    candidates_discovered: int
    unique_dramas: int
    duplicates_merged: int
    scores_created: int
    low_quality_rejected: int
    raw_results: int
    type_counts: dict[str, int]
    queue_items: list[DramaResearchQueueItemRecord]


class DatabaseDiscoveryService:
    """Database-backed hot drama discovery orchestration."""

    def __init__(
        self,
        *,
        repository: DiscoveryRepository,
        normalizer: DramaNormalizer | None = None,
        scorer: HotScoreCalculator | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repository = repository
        self._normalizer = normalizer or DramaNormalizer()
        self._scorer = scorer or HotScoreCalculator()
        self._settings = settings or get_settings()

    async def run_source(self, source: DiscoverySource) -> PersistedDiscoveryResult:
        """Run a discovery source and persist candidates, evidence, scores, and queue items."""

        run_id = uuid4()
        started_at = datetime.now(timezone.utc)
        await self._repository.create_run(
            run_id=run_id, source=source.source_name, started_at=started_at
        )
        error_count = 0
        try:
            candidates = source.discover()
            signals = source.collect_signals()
        except Exception as exc:
            await self._repository.complete_run(
                run_id=run_id,
                completed_at=datetime.now(timezone.utc),
                candidate_count=0,
                error_count=1,
            )
            raise RuntimeError(f"discovery source failed: {exc}") from exc
        observations = list(getattr(source, "observations", []))
        type_counts = Counter(
            observation.qualification.result_type.value for observation in observations
        )
        for observation in observations:
            await self._repository.add_search_observation(
                discovery_run_id=run_id,
                query=observation.query,
                provider=observation.result.source,
                result_title=observation.result.title,
                result_url=observation.result.url,
                snippet=observation.result.snippet,
                result_type=observation.qualification.result_type.value,
                extracted_title=observation.qualification.extracted_title,
                qualification_confidence=observation.qualification.confidence,
                rejection_reason=observation.qualification.rejection_reason,
                extraction_method=observation.qualification.extraction_method,
                raw_metadata=observation.result.metadata,
                observed_at=started_at,
            )

        candidate_records: dict[str, DramaCandidateRecord] = {}
        for candidate in candidates:
            record = await self._repository.upsert_candidate(candidate)
            candidate_records[candidate.normalized_title] = record

        new_signal_count_by_title: dict[str, int] = {}
        for signal in signals:
            normalized_title = self._normalizer.normalize_title(signal.drama_title)
            candidate_record = candidate_records.get(normalized_title)
            if candidate_record is None:
                continue
            existing = await self._repository.get_signal_observation(
                candidate_id=candidate_record.id,
                source=signal.source,
                source_url=str(signal.source_url),
                observed_at=signal.observed_at,
            )
            await self._repository.add_signal(candidate_record.id, signal, discovery_run_id=run_id)
            if existing is None:
                new_signal_count_by_title[normalized_title] = (
                    new_signal_count_by_title.get(normalized_title, 0) + 1
                )

        queue_items: list[DramaResearchQueueItemRecord] = []
        scores_created = 0
        low_quality_rejected = int(getattr(source, "rejected_count", 0))
        for normalized_title, candidate_record in sorted(candidate_records.items()):
            if new_signal_count_by_title.get(normalized_title, 0) == 0:
                latest = await self._repository.get_latest_hot_score(candidate_record.id)
                if latest is None:
                    pass
                else:
                    queue_item = await self._repository.get_queue_item_by_drama_id(
                        candidate_record.id
                    )
                    if queue_item is not None:
                        queue_items.append(queue_item)
                    continue
            signal_records = await self._repository.list_signals(candidate_record.id)
            if not signal_records:
                continue
            score = self._scorer.calculate(
                drama_id=candidate_record.id,
                signals=[_signal_schema_from_record(record) for record in signal_records],
            )
            await self._repository.add_hot_score(score)
            candidate_quality = float(candidate_record.candidate_quality or 100)
            candidate_record.evidence_score = (
                Decimal(str(score.evidence_score)) if score.evidence_score is not None else None
            )
            candidate_record.confidence = (
                score.confidence.value if score.confidence is not None else None
            )
            candidate_record.score_status = score.score_status.value
            scores_created += 1
            if candidate_quality < self._settings.candidate_quality_min_threshold:
                low_quality_rejected += 1
                continue
            if score.score_status.value != "DIRECT_MEASURED":
                continue
            priority = self._scorer.priority_for_score(score.hot_score)
            queue_items.append(
                await self._repository.upsert_queue_item(
                    drama_id=candidate_record.id,
                    priority=priority,
                    reason=f"HotScore {score.hot_score:.2f} using {score.algorithm_version}",
                )
            )

        await self._repository.complete_run(
            run_id=run_id,
            completed_at=datetime.now(timezone.utc),
            candidate_count=len(candidates),
            error_count=error_count,
        )
        unique_dramas = len({candidate.normalized_title for candidate in candidates})
        return PersistedDiscoveryResult(
            run_id=run_id,
            candidates_discovered=len(candidates),
            unique_dramas=unique_dramas,
            duplicates_merged=len(candidates) - unique_dramas,
            scores_created=scores_created,
            low_quality_rejected=low_quality_rejected,
            raw_results=int(getattr(source, "raw_result_count", len(observations))),
            type_counts=dict(type_counts),
            queue_items=queue_items,
        )

    async def recalculate_hot_score(
        self, candidate: DramaCandidateRecord
    ) -> tuple[DramaHotScoreRecord | None, DramaHotScoreRecord, DramaResearchQueueItemRecord]:
        """Recalculate and persist a new historical score for one candidate."""

        previous = await self._repository.get_latest_hot_score(candidate.id)
        signal_records = await self._repository.list_signals(candidate.id)
        if not signal_records:
            raise ValueError("candidate has no source signals")
        score = self._scorer.calculate(
            drama_id=candidate.id,
            signals=[_signal_schema_from_record(record) for record in signal_records],
        )
        new_score = await self._repository.add_hot_score(score)
        candidate.evidence_score = (
            Decimal(str(score.evidence_score)) if score.evidence_score is not None else None
        )
        candidate.confidence = score.confidence.value if score.confidence is not None else None
        candidate.score_status = score.score_status.value
        priority = self._scorer.priority_for_score(score.hot_score)
        queue_item = await self._repository.upsert_queue_item(
            drama_id=candidate.id,
            priority=priority,
            reason=f"HotScore {score.hot_score:.2f} using {score.algorithm_version}",
        )
        return previous, new_score, queue_item


def _signal_schema_from_record(record: DramaSourceSignalRecord) -> DramaSourceSignal:
    """Convert persisted signal evidence to scoring schema."""

    return DramaSourceSignal(
        drama_title=record.drama_title,
        source=record.source,
        source_url=record.source_url,
        rank=record.rank,
        views=record.views,
        likes=record.likes,
        comments=record.comments,
        shares=record.shares,
        published_at=record.published_at,
        observed_at=record.observed_at,
        raw_metadata=record.raw_metadata if isinstance(record.raw_metadata, dict) else {},
        discovery_query=record.discovery_query,
        snippet=record.snippet,
        evidence_score=float(record.evidence_score) if record.evidence_score is not None else None,
        confidence=EvidenceConfidence(record.confidence) if record.confidence is not None else None,
        provider=record.provider,
        extraction_method=record.extraction_method,
        extraction_weight=float(record.extraction_weight)
        if record.extraction_weight is not None
        else None,
        measurement_type=MeasurementType(record.measurement_type),
        popularity_value=record.popularity_value,
        popularity_attribution=record.popularity_attribution,
        popularity_reason=record.popularity_reason,
    )

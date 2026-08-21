"""Repositories for hot drama discovery persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import cast

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import (
    CandidateDramaDNARecord,
    CandidateEvaluationRecord,
    DiscoveryRunRecord,
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
    ResearchTaskRecord,
    SearchResultObservationRecord,
)
from drama_engine.schemas.discovery import (
    DramaCandidate,
    DramaHotScore,
    DramaSourceSignal,
    QueuePriority,
    ResearchQueueStatus,
)


class DiscoveryRepository:
    """Persistence operations for discovery evidence and queue state."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        from drama_engine.discovery.normalizer import DramaNormalizer

        self._normalizer = DramaNormalizer()

    async def get_run_by_id(self, run_id: uuid.UUID) -> DiscoveryRunRecord | None:
        """Return a discovery run by ID."""

        return await self._session.get(DiscoveryRunRecord, run_id)

    async def list_search_observations(
        self, run_id: uuid.UUID
    ) -> list[SearchResultObservationRecord]:
        """List raw search-result observations for a discovery run."""

        return list(
            await self._session.scalars(
                select(SearchResultObservationRecord)
                .where(SearchResultObservationRecord.discovery_run_id == run_id)
                .order_by(SearchResultObservationRecord.created_at)
            )
        )

    async def list_candidates_for_run(self, run_id: uuid.UUID) -> list[DramaCandidateRecord]:
        """List distinct candidates with source evidence in a discovery run."""

        result = await self._session.scalars(
            select(DramaCandidateRecord)
            .join(DramaSourceSignalRecord)
            .where(DramaSourceSignalRecord.discovery_run_id == run_id)
            .order_by(DramaCandidateRecord.normalized_title)
        )
        return list(result.unique())

    async def reset_discovery_data(self) -> dict[str, int]:
        """Delete discovery data in FK-safe order for development resets."""

        models = (
            ("candidate_drama_dna", CandidateDramaDNARecord),
            ("candidate_evaluations", CandidateEvaluationRecord),
            ("research_profiles", ResearchProfileRecord),
            ("research_evidence", ResearchEvidenceRecord),
            ("research_tasks", ResearchTaskRecord),
            ("queue_items", DramaResearchQueueItemRecord),
            ("hot_scores", DramaHotScoreRecord),
            ("observations", SearchResultObservationRecord),
            ("signals", DramaSourceSignalRecord),
            ("candidates", DramaCandidateRecord),
            ("runs", DiscoveryRunRecord),
        )
        counts: dict[str, int] = {}
        for name, model in models:
            counts[name] = int(
                await self._session.scalar(select(func.count()).select_from(model)) or 0
            )
        for _, model in models:
            await self._session.execute(delete(model))
        await self._session.flush()
        return counts

    async def create_run(
        self, *, run_id: uuid.UUID, source: str, started_at: datetime
    ) -> DiscoveryRunRecord:
        """Create a discovery run observability record."""

        record = DiscoveryRunRecord(
            id=run_id,
            source=source,
            started_at=started_at,
            candidate_count=0,
            error_count=0,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def complete_run(
        self,
        *,
        run_id: uuid.UUID,
        completed_at: datetime,
        candidate_count: int,
        error_count: int,
    ) -> DiscoveryRunRecord | None:
        """Complete a discovery run observability record."""

        record = await self._session.get(DiscoveryRunRecord, run_id)
        if record is None:
            return None
        record.completed_at = completed_at
        record.candidate_count = candidate_count
        record.error_count = error_count
        await self._session.flush()
        return record

    async def add_search_observation(
        self,
        *,
        discovery_run_id: uuid.UUID | None,
        query: str,
        provider: str,
        result_title: str,
        result_url: str,
        snippet: str,
        result_type: str,
        extracted_title: str | None,
        qualification_confidence: float | None,
        rejection_reason: str | None,
        extraction_method: str | None,
        raw_metadata: dict[str, object],
        observed_at: datetime,
    ) -> SearchResultObservationRecord:
        """Persist raw search result qualification evidence for future reprocessing."""

        record = SearchResultObservationRecord(
            discovery_run_id=discovery_run_id,
            query=query,
            provider=provider,
            result_title=result_title,
            result_url=result_url,
            snippet=snippet,
            result_type=result_type,
            extracted_title=extracted_title,
            qualification_confidence=(
                Decimal(str(qualification_confidence))
                if qualification_confidence is not None
                else None
            ),
            rejection_reason=rejection_reason,
            extraction_method=extraction_method,
            raw_metadata=raw_metadata,
            observed_at=observed_at,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def upsert_candidate(self, candidate: DramaCandidate) -> DramaCandidateRecord:
        """Create or return an existing candidate by canonical title."""

        canonical_title = candidate.canonical_title or candidate.normalized_title
        existing = await self.get_candidate_by_canonical_title(canonical_title)
        if existing is not None:
            existing.canonical_title = canonical_title
            existing.normalized_title = canonical_title
            if candidate.candidate_quality is not None:
                current_quality = float(existing.candidate_quality or 0)
                if candidate.candidate_quality > current_quality:
                    existing.candidate_quality = Decimal(str(candidate.candidate_quality))
            return existing
        record = DramaCandidateRecord(
            title=canonical_title,
            normalized_title=canonical_title,
            raw_title=candidate.raw_title,
            canonical_title=canonical_title,
            candidate_quality=(
                Decimal(str(candidate.candidate_quality))
                if candidate.candidate_quality is not None
                else None
            ),
            genre=candidate.genre,
            source=candidate.source,
            source_url=str(candidate.source_url),
            discovered_at=candidate.discovered_at,
            discovery_query=candidate.discovery_query,
            candidate_metadata=candidate.metadata,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_candidate_by_id(self, candidate_id: uuid.UUID) -> DramaCandidateRecord | None:
        """Return a candidate by ID."""

        return await self._session.get(DramaCandidateRecord, candidate_id)

    async def get_candidate_by_canonical_title(
        self, canonical_title: str
    ) -> DramaCandidateRecord | None:
        """Return a candidate by canonical title, including legacy normalized rows."""

        direct = cast(
            "DramaCandidateRecord | None",
            await self._session.scalar(
                select(DramaCandidateRecord).where(
                    DramaCandidateRecord.canonical_title == canonical_title
                )
            ),
        )
        if direct is not None:
            return direct
        legacy = cast(
            "DramaCandidateRecord | None",
            await self._session.scalar(
                select(DramaCandidateRecord).where(
                    DramaCandidateRecord.normalized_title == canonical_title
                )
            ),
        )
        if legacy is not None:
            return legacy
        for candidate in await self.list_candidates(limit=None):
            title = candidate.canonical_title or candidate.normalized_title
            try:
                if self._normalizer.normalize_title(title) == canonical_title:
                    return candidate
            except ValueError:
                continue
        return None

    async def get_candidate_by_normalized_title(
        self, normalized_title: str
    ) -> DramaCandidateRecord | None:
        """Return a candidate by normalized title."""

        return cast(
            "DramaCandidateRecord | None",
            await self._session.scalar(
                select(DramaCandidateRecord).where(
                    DramaCandidateRecord.normalized_title == normalized_title
                )
            ),
        )

    async def list_candidates(self, limit: int | None = None) -> list[DramaCandidateRecord]:
        """List candidates ordered by title."""

        statement = select(DramaCandidateRecord).order_by(DramaCandidateRecord.normalized_title)
        if limit is not None:
            statement = statement.limit(limit)
        return list(await self._session.scalars(statement))

    async def add_signal(
        self,
        candidate_id: uuid.UUID,
        signal: DramaSourceSignal,
        discovery_run_id: uuid.UUID | None = None,
    ) -> DramaSourceSignalRecord:
        """Persist source evidence for a candidate, avoiding exact duplicate observations."""

        existing = await self.get_signal_observation(
            candidate_id=candidate_id,
            source=signal.source,
            source_url=str(signal.source_url),
            observed_at=signal.observed_at,
        )
        if existing is not None:
            return existing
        record = DramaSourceSignalRecord(
            candidate_id=candidate_id,
            discovery_run_id=discovery_run_id,
            drama_title=signal.drama_title,
            source=signal.source,
            source_url=str(signal.source_url),
            rank=signal.rank,
            views=signal.views,
            likes=signal.likes,
            comments=signal.comments,
            shares=signal.shares,
            published_at=signal.published_at,
            observed_at=signal.observed_at,
            raw_metadata=signal.raw_metadata,
            discovery_query=signal.discovery_query,
            snippet=signal.snippet,
            evidence_score=Decimal(str(signal.evidence_score))
            if signal.evidence_score is not None
            else None,
            confidence=signal.confidence.value if signal.confidence is not None else None,
            provider=signal.provider,
            extraction_method=signal.extraction_method,
            extraction_weight=(
                Decimal(str(signal.extraction_weight))
                if signal.extraction_weight is not None
                else None
            ),
            measurement_type=signal.measurement_type.value,
            popularity_value=signal.popularity_value,
            popularity_attribution=signal.popularity_attribution,
            popularity_reason=signal.popularity_reason,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_signal_observation(
        self,
        *,
        candidate_id: uuid.UUID,
        source: str,
        source_url: str,
        observed_at: datetime,
    ) -> DramaSourceSignalRecord | None:
        """Return an existing source observation if present."""

        return cast(
            "DramaSourceSignalRecord | None",
            await self._session.scalar(
                select(DramaSourceSignalRecord).where(
                    DramaSourceSignalRecord.candidate_id == candidate_id,
                    DramaSourceSignalRecord.source == source,
                    DramaSourceSignalRecord.source_url == source_url,
                    DramaSourceSignalRecord.observed_at == observed_at,
                )
            ),
        )

    async def list_signals(self, candidate_id: uuid.UUID) -> list[DramaSourceSignalRecord]:
        """List evidence signals for a candidate."""

        return list(
            await self._session.scalars(
                select(DramaSourceSignalRecord)
                .where(DramaSourceSignalRecord.candidate_id == candidate_id)
                .order_by(DramaSourceSignalRecord.observed_at)
            )
        )

    async def add_hot_score(self, score: DramaHotScore) -> DramaHotScoreRecord:
        """Persist a historical hot score."""

        record = DramaHotScoreRecord(
            drama_id=score.drama_id,
            absolute_popularity_score=Decimal(str(score.absolute_popularity_score)),
            growth_score=Decimal(str(score.growth_score)),
            ranking_score=Decimal(str(score.ranking_score)),
            freshness_score=Decimal(str(score.freshness_score)),
            cross_platform_score=Decimal(str(score.cross_platform_score)),
            discussion_score=Decimal(str(score.discussion_score)),
            hot_score=Decimal(str(score.hot_score)),
            algorithm_version=score.algorithm_version,
            calculated_at=score.calculated_at,
            evidence_score=Decimal(str(score.evidence_score))
            if score.evidence_score is not None
            else None,
            confidence=score.confidence.value if score.confidence is not None else None,
            score_status=score.score_status.value,
            extraction_weight=(
                Decimal(str(score.extraction_weight))
                if score.extraction_weight is not None
                else None
            ),
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def list_hot_scores(self, drama_id: uuid.UUID) -> list[DramaHotScoreRecord]:
        """List historical scores for a candidate."""

        return list(
            await self._session.scalars(
                select(DramaHotScoreRecord)
                .where(DramaHotScoreRecord.drama_id == drama_id)
                .order_by(DramaHotScoreRecord.calculated_at)
            )
        )

    async def get_latest_hot_score(self, drama_id: uuid.UUID) -> DramaHotScoreRecord | None:
        """Return latest score for a candidate."""

        return cast(
            "DramaHotScoreRecord | None",
            await self._session.scalar(
                select(DramaHotScoreRecord)
                .where(DramaHotScoreRecord.drama_id == drama_id)
                .order_by(
                    DramaHotScoreRecord.calculated_at.desc(), DramaHotScoreRecord.created_at.desc()
                )
                .limit(1)
            ),
        )

    async def upsert_queue_item(
        self,
        *,
        drama_id: uuid.UUID,
        priority: QueuePriority,
        reason: str,
        status: ResearchQueueStatus = ResearchQueueStatus.QUEUED,
    ) -> DramaResearchQueueItemRecord:
        """Create or update a queue item by drama ID."""

        existing = await self.get_queue_item_by_drama_id(drama_id)
        if existing is not None:
            existing.priority = priority.value
            existing.reason = reason
            return existing
        record = DramaResearchQueueItemRecord(
            drama_id=drama_id,
            priority=priority.value,
            status=status.value,
            reason=reason,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_queue_item_by_id(
        self, queue_id: uuid.UUID
    ) -> DramaResearchQueueItemRecord | None:
        """Return queue item by ID."""

        return await self._session.get(DramaResearchQueueItemRecord, queue_id)

    async def get_queue_item_by_drama_id(
        self, drama_id: uuid.UUID
    ) -> DramaResearchQueueItemRecord | None:
        """Return queue item for drama ID."""

        return cast(
            "DramaResearchQueueItemRecord | None",
            await self._session.scalar(
                select(DramaResearchQueueItemRecord).where(
                    DramaResearchQueueItemRecord.drama_id == drama_id
                )
            ),
        )

    async def list_queue_items(self) -> list[DramaResearchQueueItemRecord]:
        """List queue items."""

        return list(await self._session.scalars(select(DramaResearchQueueItemRecord)))

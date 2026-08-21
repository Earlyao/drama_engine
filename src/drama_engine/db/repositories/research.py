"""Repositories for candidate research persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaResearchQueueItemRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
    ResearchTaskRecord,
)
from drama_engine.schemas.research import (
    ResearchConfidence,
    ResearchEvidence,
    ResearchProfile,
    ResearchStatus,
    ResearchTaskPriority,
    ResearchTaskStatus,
)

LEGAL_TASK_TRANSITIONS: dict[ResearchTaskStatus, set[ResearchTaskStatus]] = {
    ResearchTaskStatus.PENDING: {ResearchTaskStatus.RUNNING},
    ResearchTaskStatus.RUNNING: {ResearchTaskStatus.COMPLETED, ResearchTaskStatus.FAILED},
    ResearchTaskStatus.FAILED: {ResearchTaskStatus.RETRYING, ResearchTaskStatus.BLOCKED},
    ResearchTaskStatus.RETRYING: {ResearchTaskStatus.RUNNING},
    ResearchTaskStatus.COMPLETED: {ResearchTaskStatus.RUNNING},
    ResearchTaskStatus.BLOCKED: set(),
}
RUNNABLE_TASK_STATUSES = {
    ResearchTaskStatus.PENDING.value,
    ResearchTaskStatus.RETRYING.value,
    ResearchTaskStatus.COMPLETED.value,
}


class ResearchRepository:
    """Persistence operations for the research pipeline."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_candidate(self, candidate_id: uuid.UUID) -> DramaCandidateRecord | None:
        """Return a discovery candidate."""

        return await self._session.get(DramaCandidateRecord, candidate_id)

    async def list_queue_items(self) -> list[DramaResearchQueueItemRecord]:
        """Return discovery queue items eligible for research task creation."""

        return list(
            await self._session.scalars(
                select(DramaResearchQueueItemRecord).order_by(
                    DramaResearchQueueItemRecord.priority,
                    DramaResearchQueueItemRecord.created_at,
                )
            )
        )

    async def get_task(self, task_id: uuid.UUID) -> ResearchTaskRecord | None:
        """Return one research task."""

        return await self._session.get(ResearchTaskRecord, task_id)

    async def get_task_by_candidate(self, candidate_id: uuid.UUID) -> ResearchTaskRecord | None:
        """Return the idempotent task for one candidate, if present."""

        return cast(
            "ResearchTaskRecord | None",
            await self._session.scalar(
                select(ResearchTaskRecord).where(ResearchTaskRecord.candidate_id == candidate_id)
            ),
        )

    async def list_tasks(
        self, status: ResearchTaskStatus | None = None
    ) -> list[ResearchTaskRecord]:
        """List research tasks, optionally by status."""

        statement = select(ResearchTaskRecord).order_by(
            ResearchTaskRecord.priority, ResearchTaskRecord.created_at
        )
        if status is not None:
            statement = statement.where(ResearchTaskRecord.status == status.value)
        return list(await self._session.scalars(statement))

    async def upsert_task_for_candidate(
        self,
        *,
        candidate_id: uuid.UUID,
        queue_item_id: uuid.UUID | None,
        priority: ResearchTaskPriority,
        now: datetime,
    ) -> ResearchTaskRecord:
        """Create one task per candidate, preserving existing active task state."""

        existing = await self.get_task_by_candidate(candidate_id)
        if existing is not None:
            if existing.status == ResearchTaskStatus.FAILED.value:
                existing.priority = priority.value
            existing.updated_at = now
            return existing
        record = ResearchTaskRecord(
            candidate_id=candidate_id,
            queue_item_id=queue_item_id,
            priority=priority.value,
            status=ResearchTaskStatus.PENDING.value,
            attempt_count=0,
            raw_metadata={},
        )
        self._session.add(record)
        try:
            await self._session.flush()
        except IntegrityError:
            await self._session.rollback()
            existing = await self.get_task_by_candidate(candidate_id)
            if existing is None:
                raise
            return existing
        return record

    async def set_task_status(
        self,
        task: ResearchTaskRecord,
        status: ResearchTaskStatus,
        *,
        now: datetime,
        error: str | None = None,
    ) -> ResearchTaskRecord:
        """Update task lifecycle state."""

        current = ResearchTaskStatus(task.status)
        if status not in LEGAL_TASK_TRANSITIONS[current]:
            raise ValueError(f"illegal research task transition: {current.value} -> {status.value}")
        task.status = status.value
        task.last_error = error
        task.updated_at = now
        if status in {ResearchTaskStatus.RUNNING, ResearchTaskStatus.RETRYING}:
            task.started_at = now
            task.completed_at = None
        terminal_statuses = {
            ResearchTaskStatus.COMPLETED,
            ResearchTaskStatus.FAILED,
            ResearchTaskStatus.BLOCKED,
        }
        if status in terminal_statuses:
            task.completed_at = now
        if status is ResearchTaskStatus.RUNNING:
            task.attempt_count += 1
        await self._session.flush()
        return task

    async def claim_task_for_run(self, task_id: uuid.UUID, *, now: datetime) -> ResearchTaskRecord:
        """Atomically claim a runnable task for one worker."""

        result = cast(
            "CursorResult[Any]",
            await self._session.execute(
                update(ResearchTaskRecord)
                .where(
                    ResearchTaskRecord.id == task_id,
                    ResearchTaskRecord.status.in_(RUNNABLE_TASK_STATUSES),
                )
                .values(
                    status=ResearchTaskStatus.RUNNING.value,
                    attempt_count=ResearchTaskRecord.attempt_count + 1,
                    started_at=now,
                    completed_at=None,
                    last_error=None,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            ),
        )
        if result.rowcount != 1:
            task = await self.get_task(task_id)
            if task is None:
                raise ValueError(f"research task not found: {task_id}")
            raise ValueError(f"research task is not runnable from status {task.status}")
        task = await self.get_task(task_id)
        if task is None:
            raise ValueError(f"research task not found after claim: {task_id}")
        await self._session.refresh(task)
        return task

    async def add_evidence(self, evidence: ResearchEvidence) -> ResearchEvidenceRecord:
        """Persist one evidence item, avoiding exact duplicate facts."""

        existing = await self._session.scalar(
            select(ResearchEvidenceRecord).where(
                ResearchEvidenceRecord.candidate_id == evidence.candidate_id,
                ResearchEvidenceRecord.source_url == str(evidence.source_url),
                ResearchEvidenceRecord.field == evidence.field,
                ResearchEvidenceRecord.value == evidence.value,
            )
        )
        if existing is not None:
            metadata = existing.raw_metadata if isinstance(existing.raw_metadata, dict) else {}
            merged = {**metadata, **evidence.raw_metadata}
            existing.raw_metadata = merged
            existing.source_type = evidence.source_type.value
            existing.extraction_method = evidence.extraction_method
            existing.confidence = evidence.confidence.value
            existing.research_task_id = evidence.research_task_id
            await self._session.flush()
            return existing
        record = ResearchEvidenceRecord(
            candidate_id=evidence.candidate_id,
            research_task_id=evidence.research_task_id,
            source=evidence.source,
            source_url=str(evidence.source_url),
            source_title=evidence.source_title,
            source_type=evidence.source_type.value,
            published_at=evidence.published_at,
            content=evidence.content,
            snippet=evidence.snippet,
            collected_at=evidence.collected_at,
            evidence_type=evidence.evidence_type.value,
            field=evidence.field,
            value=evidence.value,
            extraction_method=evidence.extraction_method,
            confidence=evidence.confidence.value,
            raw_metadata=evidence.raw_metadata,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def list_evidence(self, candidate_id: uuid.UUID) -> list[ResearchEvidenceRecord]:
        """List research evidence for one candidate."""

        return list(
            await self._session.scalars(
                select(ResearchEvidenceRecord)
                .where(ResearchEvidenceRecord.candidate_id == candidate_id)
                .order_by(ResearchEvidenceRecord.collected_at, ResearchEvidenceRecord.field)
            )
        )

    async def list_evidence_for_task(self, task_id: uuid.UUID) -> list[ResearchEvidenceRecord]:
        """List research evidence collected by one task."""

        return list(
            await self._session.scalars(
                select(ResearchEvidenceRecord)
                .where(ResearchEvidenceRecord.research_task_id == task_id)
                .order_by(ResearchEvidenceRecord.collected_at, ResearchEvidenceRecord.field)
            )
        )

    async def upsert_profile(self, profile: ResearchProfile) -> ResearchProfileRecord:
        """Create or update the current research profile for a candidate."""

        existing = cast(
            "ResearchProfileRecord | None",
            await self._session.scalar(
                select(ResearchProfileRecord).where(
                    ResearchProfileRecord.candidate_id == profile.candidate_id
                )
            ),
        )
        values: dict[str, Any] = {
            "title": profile.title,
            "canonical_title": profile.canonical_title,
            "platform": profile.platform,
            "release_date": profile.release_date,
            "status": profile.status,
            "episode_count": profile.episode_count,
            "genre": profile.genre,
            "sub_genre": profile.sub_genre,
            "lead_actor": profile.lead_actor,
            "lead_actress": profile.lead_actress,
            "production_company": profile.production_company,
            "popularity": profile.popularity,
            "conflicts": [conflict.model_dump(mode="json") for conflict in profile.conflicts],
            "field_evidence_ids": {
                field: [str(evidence_id) for evidence_id in evidence_ids]
                for field, evidence_ids in profile.field_evidence_ids.items()
            },
            "research_status": profile.research_status.value,
            "research_confidence": profile.research_confidence.value,
            "research_score": (
                Decimal(str(profile.research_score)) if profile.research_score is not None else None
            ),
            "score_breakdown": profile.score_breakdown,
            "updated_at": profile.updated_at,
        }
        if existing is None:
            record = ResearchProfileRecord(candidate_id=profile.candidate_id, **values)
            self._session.add(record)
            await self._session.flush()
            return record
        for key, value in values.items():
            setattr(existing, key, value)
        await self._session.flush()
        return existing

    async def get_profile(self, candidate_id: uuid.UUID) -> ResearchProfileRecord | None:
        """Return the current research profile for one candidate."""

        return cast(
            "ResearchProfileRecord | None",
            await self._session.scalar(
                select(ResearchProfileRecord).where(
                    ResearchProfileRecord.candidate_id == candidate_id
                )
            ),
        )

    async def list_profiles(self) -> list[ResearchProfileRecord]:
        """List current research profiles."""

        return list(
            await self._session.scalars(
                select(ResearchProfileRecord).order_by(ResearchProfileRecord.research_score.desc())
            )
        )


__all__ = [
    "ResearchConfidence",
    "ResearchRepository",
    "ResearchStatus",
    "ResearchTaskPriority",
    "ResearchTaskStatus",
]

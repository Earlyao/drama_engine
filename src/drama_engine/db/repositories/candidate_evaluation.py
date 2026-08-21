"""Repository for final candidate evaluations."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import CandidateEvaluationRecord
from drama_engine.schemas.candidate_evaluation import CandidateEvaluation


class CandidateEvaluationRepository:
    """Persistence operations for deterministic candidate evaluations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, evaluation: CandidateEvaluation) -> CandidateEvaluationRecord:
        """Persist an evaluation snapshot."""

        record = CandidateEvaluationRecord(
            candidate_id=evaluation.candidate_id,
            research_profile_id=evaluation.research_profile_id,
            candidate_status=evaluation.candidate_status.value,
            evaluation_score=Decimal(str(evaluation.evaluation_score)),
            confidence=evaluation.confidence,
            recommendation=evaluation.recommendation,
            reason=evaluation.reason,
            supporting_evidence_ids=[str(item) for item in evaluation.supporting_evidence_ids],
            score_breakdown=evaluation.score_breakdown,
            risk_flags=evaluation.risk_flags,
            algorithm_version=evaluation.algorithm_version,
            created_at=evaluation.created_at,
            updated_at=evaluation.created_at,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_latest(self, candidate_id: uuid.UUID) -> CandidateEvaluationRecord | None:
        """Return latest evaluation for one candidate."""

        return cast(
            "CandidateEvaluationRecord | None",
            await self._session.scalar(
                select(CandidateEvaluationRecord)
                .where(CandidateEvaluationRecord.candidate_id == candidate_id)
                .order_by(CandidateEvaluationRecord.created_at.desc())
                .limit(1)
            ),
        )

    async def list_latest(self) -> list[CandidateEvaluationRecord]:
        """List latest evaluation snapshot per candidate."""

        all_records = list(
            await self._session.scalars(
                select(CandidateEvaluationRecord).order_by(
                    CandidateEvaluationRecord.candidate_id,
                    CandidateEvaluationRecord.created_at.desc(),
                )
            )
        )
        latest: dict[uuid.UUID, CandidateEvaluationRecord] = {}
        for record in all_records:
            latest.setdefault(record.candidate_id, record)
        return sorted(
            latest.values(),
            key=lambda record: float(record.evaluation_score),
            reverse=True,
        )

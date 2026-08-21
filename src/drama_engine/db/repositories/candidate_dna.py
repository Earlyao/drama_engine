"""Repository for candidate Drama DNA records."""

from __future__ import annotations

import uuid
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import CandidateDramaDNARecord
from drama_engine.schemas.candidate_dna import CandidateDramaDNA


class CandidateDNARepository:
    """Persistence operations for candidate Drama DNA."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, dna: CandidateDramaDNA) -> CandidateDramaDNARecord:
        """Persist a candidate Drama DNA snapshot."""

        record = CandidateDramaDNARecord(
            candidate_id=dna.candidate_id,
            evaluation_id=dna.evaluation_id,
            candidate_status=dna.candidate_status,
            overall_confidence=dna.overall_confidence,
            dna_fields=dna.fields_json(),
            supporting_evidence_ids=[str(item) for item in dna.supporting_evidence_ids],
            algorithm_version=dna.algorithm_version,
            created_at=dna.created_at,
            updated_at=dna.created_at,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def get_latest(self, candidate_id: uuid.UUID) -> CandidateDramaDNARecord | None:
        """Return latest DNA extraction for a candidate."""

        return cast(
            "CandidateDramaDNARecord | None",
            await self._session.scalar(
                select(CandidateDramaDNARecord)
                .where(CandidateDramaDNARecord.candidate_id == candidate_id)
                .order_by(CandidateDramaDNARecord.created_at.desc())
                .limit(1)
            ),
        )

    async def list_latest(self) -> list[CandidateDramaDNARecord]:
        """List latest DNA extraction per candidate."""

        records = list(
            await self._session.scalars(
                select(CandidateDramaDNARecord).order_by(
                    CandidateDramaDNARecord.candidate_id,
                    CandidateDramaDNARecord.created_at.desc(),
                )
            )
        )
        latest: dict[uuid.UUID, CandidateDramaDNARecord] = {}
        for record in records:
            latest.setdefault(record.candidate_id, record)
        return sorted(latest.values(), key=lambda record: record.created_at, reverse=True)

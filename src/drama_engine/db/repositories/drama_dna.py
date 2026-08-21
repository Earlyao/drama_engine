"""Repository for DramaDNA persistence operations."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import DramaDNA


class DramaDNARepository:
    """Persistence operations for extracted drama DNA."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, dna: DramaDNA) -> DramaDNA:
        """Persist a drama DNA record."""

        self._session.add(dna)
        await self._session.flush()
        return dna

    async def get_by_id(self, dna_id: uuid.UUID) -> DramaDNA | None:
        """Return a drama DNA record by ID, if present."""

        return await self._session.get(DramaDNA, dna_id)

    async def list_by_sample_id(self, sample_id: uuid.UUID) -> list[DramaDNA]:
        """Return DNA versions for a sample."""

        result = await self._session.scalars(
            select(DramaDNA).where(DramaDNA.sample_id == sample_id).order_by(DramaDNA.created_at)
        )
        return list(result)

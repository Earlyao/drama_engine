"""Repository for DramaSample persistence operations."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import DramaSample


class DramaSampleRepository:
    """Persistence operations for drama samples."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, sample: DramaSample) -> DramaSample:
        """Persist a drama sample."""

        self._session.add(sample)
        await self._session.flush()
        return sample

    async def get_by_id(self, sample_id: uuid.UUID) -> DramaSample | None:
        """Return a drama sample by ID, if present."""

        return await self._session.get(DramaSample, sample_id)

    async def list(self, limit: int = 100, offset: int = 0) -> list[DramaSample]:
        """Return drama samples ordered by creation time."""

        result = await self._session.scalars(
            select(DramaSample).order_by(DramaSample.created_at).limit(limit).offset(offset)
        )
        return list(result)

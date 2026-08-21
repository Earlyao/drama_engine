"""Repository for StoryCandidate persistence operations."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import StoryCandidate


class StoryCandidateRepository:
    """Persistence operations for story candidates."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, candidate: StoryCandidate) -> StoryCandidate:
        """Persist a story candidate."""

        self._session.add(candidate)
        await self._session.flush()
        return candidate

    async def get_by_id(self, candidate_id: uuid.UUID) -> StoryCandidate | None:
        """Return a story candidate by ID, if present."""

        return await self._session.get(StoryCandidate, candidate_id)

    async def list_by_project_id(self, project_id: uuid.UUID) -> list[StoryCandidate]:
        """Return candidates for a story project."""

        result = await self._session.scalars(
            select(StoryCandidate)
            .where(StoryCandidate.project_id == project_id)
            .order_by(StoryCandidate.candidate_index, StoryCandidate.version)
        )
        return list(result)

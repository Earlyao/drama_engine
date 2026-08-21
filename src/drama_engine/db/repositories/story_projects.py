"""Repository for StoryProject persistence operations."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import StoryProject


class StoryProjectRepository:
    """Persistence operations for story projects."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, project: StoryProject) -> StoryProject:
        """Persist a story project."""

        self._session.add(project)
        await self._session.flush()
        return project

    async def get_by_id(self, project_id: uuid.UUID) -> StoryProject | None:
        """Return a story project by ID, if present."""

        return await self._session.get(StoryProject, project_id)

    async def list(self, limit: int = 100, offset: int = 0) -> list[StoryProject]:
        """Return story projects ordered by creation time."""

        result = await self._session.scalars(
            select(StoryProject).order_by(StoryProject.created_at).limit(limit).offset(offset)
        )
        return list(result)

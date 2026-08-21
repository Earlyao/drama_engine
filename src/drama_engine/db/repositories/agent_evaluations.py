"""Repository for AgentEvaluation persistence operations."""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import AgentEvaluation

MIN_SCORE = Decimal("0")
MAX_SCORE = Decimal("10")


class AgentEvaluationRepository:
    """Persistence operations for agent evaluations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, evaluation: AgentEvaluation) -> AgentEvaluation:
        """Persist an agent evaluation after application-level score validation."""

        self._validate_score(evaluation.score)
        self._session.add(evaluation)
        await self._session.flush()
        return evaluation

    async def get_by_id(self, evaluation_id: uuid.UUID) -> AgentEvaluation | None:
        """Return an agent evaluation by ID, if present."""

        return await self._session.get(AgentEvaluation, evaluation_id)

    async def list_by_candidate_id(self, candidate_id: uuid.UUID) -> list[AgentEvaluation]:
        """Return evaluations for a story candidate."""

        result = await self._session.scalars(
            select(AgentEvaluation)
            .where(AgentEvaluation.candidate_id == candidate_id)
            .order_by(AgentEvaluation.created_at)
        )
        return list(result)

    @staticmethod
    def _validate_score(score: Decimal) -> None:
        """Validate the application-supported 0-10 score range."""

        if score < MIN_SCORE or score > MAX_SCORE:
            raise ValueError("AgentEvaluation.score must be between 0 and 10")

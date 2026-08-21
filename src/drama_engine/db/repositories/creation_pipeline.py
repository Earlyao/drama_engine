"""Repositories for story blueprint, outline, scripts, and evaluations."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.db.models import (
    EpisodeOutlineRecord,
    GeneratedScriptRecord,
    ScriptEvaluationRecord,
    StoryBlueprintRecord,
)


class CreationPipelineRepository:
    """Persistence for generated creative artifacts with idempotent upserts."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert_blueprint(
        self,
        *,
        candidate_id: uuid.UUID,
        dna_id: uuid.UUID,
        blueprint: dict[str, Any],
        evidence_ids: list[str],
        algorithm_version: str,
    ) -> StoryBlueprintRecord:
        record = await self.get_blueprint(candidate_id)
        if record is None:
            record = StoryBlueprintRecord(
                candidate_id=candidate_id,
                dna_id=dna_id,
                blueprint=blueprint,
                evidence_ids=evidence_ids,
                algorithm_version=algorithm_version,
            )
            self._session.add(record)
        else:
            record.dna_id = dna_id
            record.blueprint = blueprint
            record.evidence_ids = evidence_ids
            record.algorithm_version = algorithm_version
        await self._session.flush()
        return record

    async def get_blueprint(self, candidate_id: uuid.UUID) -> StoryBlueprintRecord | None:
        return cast(
            "StoryBlueprintRecord | None",
            await self._session.scalar(
                select(StoryBlueprintRecord).where(
                    StoryBlueprintRecord.candidate_id == candidate_id
                )
            ),
        )

    async def list_blueprints(self) -> list[StoryBlueprintRecord]:
        return list(await self._session.scalars(select(StoryBlueprintRecord)))

    async def upsert_outline(
        self,
        *,
        candidate_id: uuid.UUID,
        blueprint_id: uuid.UUID,
        episodes: list[dict[str, Any]],
        algorithm_version: str,
    ) -> EpisodeOutlineRecord:
        record = await self.get_outline(candidate_id)
        if record is None:
            record = EpisodeOutlineRecord(
                candidate_id=candidate_id,
                blueprint_id=blueprint_id,
                episodes=episodes,
                algorithm_version=algorithm_version,
            )
            self._session.add(record)
        else:
            record.blueprint_id = blueprint_id
            record.episodes = episodes
            record.algorithm_version = algorithm_version
        await self._session.flush()
        return record

    async def get_outline(self, candidate_id: uuid.UUID) -> EpisodeOutlineRecord | None:
        return cast(
            "EpisodeOutlineRecord | None",
            await self._session.scalar(
                select(EpisodeOutlineRecord).where(
                    EpisodeOutlineRecord.candidate_id == candidate_id
                )
            ),
        )

    async def upsert_script(
        self,
        *,
        candidate_id: uuid.UUID,
        outline_id: uuid.UUID,
        episode_number: int,
        title: str,
        script: str,
        metadata: dict[str, Any],
        algorithm_version: str,
    ) -> GeneratedScriptRecord:
        record = await self.get_script(candidate_id, episode_number)
        if record is None:
            record = GeneratedScriptRecord(
                candidate_id=candidate_id,
                outline_id=outline_id,
                episode_number=episode_number,
                title=title,
                script=script,
                script_metadata=metadata,
                algorithm_version=algorithm_version,
            )
            self._session.add(record)
        else:
            record.outline_id = outline_id
            record.title = title
            record.script = script
            record.script_metadata = metadata
            record.algorithm_version = algorithm_version
        await self._session.flush()
        return record

    async def get_script(
        self, candidate_id: uuid.UUID, episode_number: int
    ) -> GeneratedScriptRecord | None:
        return cast(
            "GeneratedScriptRecord | None",
            await self._session.scalar(
                select(GeneratedScriptRecord).where(
                    GeneratedScriptRecord.candidate_id == candidate_id,
                    GeneratedScriptRecord.episode_number == episode_number,
                )
            ),
        )

    async def list_scripts(self, candidate_id: uuid.UUID) -> list[GeneratedScriptRecord]:
        return list(
            await self._session.scalars(
                select(GeneratedScriptRecord)
                .where(GeneratedScriptRecord.candidate_id == candidate_id)
                .order_by(GeneratedScriptRecord.episode_number)
            )
        )

    async def upsert_script_evaluation(
        self,
        *,
        candidate_id: uuid.UUID,
        overall_score: float,
        status: str,
        score_breakdown: dict[str, float],
        risk_flags: list[str],
        problems: list[str],
        recommendations: list[str],
        algorithm_version: str,
    ) -> ScriptEvaluationRecord:
        record = await self.get_script_evaluation(candidate_id)
        values = {
            "overall_score": Decimal(str(overall_score)),
            "status": status,
            "score_breakdown": score_breakdown,
            "risk_flags": risk_flags,
            "problems": problems,
            "recommendations": recommendations,
            "algorithm_version": algorithm_version,
        }
        if record is None:
            record = ScriptEvaluationRecord(candidate_id=candidate_id, **values)
            self._session.add(record)
        else:
            for key, value in values.items():
                setattr(record, key, value)
        await self._session.flush()
        return record

    async def get_script_evaluation(self, candidate_id: uuid.UUID) -> ScriptEvaluationRecord | None:
        return cast(
            "ScriptEvaluationRecord | None",
            await self._session.scalar(
                select(ScriptEvaluationRecord).where(
                    ScriptEvaluationRecord.candidate_id == candidate_id
                )
            ),
        )

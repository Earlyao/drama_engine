"""Pydantic schemas for source drama samples."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from drama_engine.schemas.common import DomainModel, JSONDict, NonEmptyString


class DramaSampleInput(DomainModel):
    """Input contract for a source drama sample."""

    title: NonEmptyString
    genre: str | None = None
    source_type: NonEmptyString
    script_text: NonEmptyString
    episode_count: Annotated[int, Field(ge=0)] | None = None
    target_audience: str | None = None
    metadata: JSONDict = Field(default_factory=dict)

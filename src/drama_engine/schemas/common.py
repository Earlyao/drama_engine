"""Common Pydantic schema helpers for Drama Engine domain contracts."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Identifier = UUID
NonEmptyString = Annotated[str, Field(min_length=1)]
Score = Annotated[float, Field(ge=0, le=10)]
Confidence = Annotated[float, Field(ge=0, le=1)]
PositiveEpisodeNumber = Annotated[int, Field(ge=1)]
JSONDict = dict[str, Any]
StringList = list[NonEmptyString]


class DomainModel(BaseModel):
    """Base class for strict domain schemas."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

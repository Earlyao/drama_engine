"""Pydantic schemas for original story candidates and generation inputs."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from drama_engine.schemas.common import DomainModel, JSONDict, NonEmptyString, StringList
from drama_engine.schemas.drama_dna import DramaDNA


class StoryWorld(DomainModel):
    """Original story world contract."""

    setting: NonEmptyString
    social_environment: NonEmptyString
    time_period: NonEmptyString
    visual_identity: NonEmptyString


class Protagonist(DomainModel):
    """Original protagonist contract."""

    name: NonEmptyString
    occupation: NonEmptyString
    apparent_identity: NonEmptyString
    real_identity: str | None = None
    motivation: NonEmptyString
    hidden_agenda: NonEmptyString
    weakness: NonEmptyString
    agency: NonEmptyString


class Character(DomainModel):
    """Supporting or opposing character contract."""

    name: NonEmptyString
    role: NonEmptyString
    motivation: NonEmptyString
    relationship_to_protagonist: NonEmptyString
    conflict_with_protagonist: NonEmptyString


class StoryCandidate(DomainModel):
    """Stable LLM/application contract for an original story candidate."""

    title: NonEmptyString
    logline: NonEmptyString
    world: StoryWorld
    protagonist: Protagonist
    characters: list[Character] = Field(min_length=1)
    hidden_agenda: NonEmptyString
    core_conflict: NonEmptyString
    mystery_engine: NonEmptyString
    reveal_engine: NonEmptyString
    emotion_engine: NonEmptyString
    episode_engine: NonEmptyString
    production_constraints: JSONDict = Field(default_factory=dict)
    forbidden_source_elements: StringList = Field(default_factory=list)


class StoryGenerationInput(DomainModel):
    """Input contract for future story generation services."""

    dna: DramaDNA
    genre: str | None = None
    target_audience: str | None = None
    constraints: JSONDict = Field(default_factory=dict)
    candidate_count: Annotated[int, Field(ge=1, le=20)] = 10

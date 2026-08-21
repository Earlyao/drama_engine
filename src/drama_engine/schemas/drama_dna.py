"""Pydantic schemas for abstract Drama DNA structures."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from drama_engine.schemas.common import Confidence, DomainModel, NonEmptyString, StringList


class HookDNA(DomainModel):
    """Reusable hook mechanics extracted from source material."""

    hook_type: NonEmptyString
    hook_window_seconds: Annotated[int, Field(ge=1, le=30)]
    curiosity_gap: NonEmptyString
    opening_conflict: NonEmptyString


class ConflictDNA(DomainModel):
    """Reusable conflict mechanics."""

    primary_engine: NonEmptyString
    secondary_engines: StringList = Field(default_factory=list)
    conflict_escalation: NonEmptyString


class EmotionDNA(DomainModel):
    """Reusable emotional mechanics."""

    dominant_emotions: StringList
    emotional_sequence: StringList
    payoff_type: NonEmptyString
    fatigue_risks: StringList = Field(default_factory=list)


class RevealDNA(DomainModel):
    """Reusable reveal mechanics."""

    reveal_types: StringList
    reveal_frequency: NonEmptyString
    information_asymmetry: NonEmptyString
    delayed_reveal_pattern: NonEmptyString


class CliffhangerDNA(DomainModel):
    """Reusable cliffhanger mechanics."""

    cliffhanger_types: StringList
    average_frequency: NonEmptyString
    unanswered_question_pattern: NonEmptyString


class CharacterDNA(DomainModel):
    """Reusable character mechanics."""

    protagonist_archetype: NonEmptyString
    antagonist_archetype: NonEmptyString
    relationship_engine: NonEmptyString
    status_change_pattern: NonEmptyString
    agency_pattern: NonEmptyString


class ProductionDNA(DomainModel):
    """Reusable production complexity profile."""

    typical_scene_count: Annotated[int, Field(ge=0)]
    typical_character_count: Annotated[int, Field(ge=0)]
    location_complexity: NonEmptyString
    action_complexity: NonEmptyString
    visual_dependencies: StringList = Field(default_factory=list)


class DramaDNA(DomainModel):
    """Stable LLM/application contract for extracted abstract drama DNA."""

    version: NonEmptyString
    hook: HookDNA
    conflict: ConflictDNA
    emotion: EmotionDNA
    reveal: RevealDNA
    cliffhanger: CliffhangerDNA
    character: CharacterDNA
    production: ProductionDNA
    forbidden_elements: StringList = Field(default_factory=list)
    confidence: Confidence

"""Pydantic schemas for pilot episode planning and scripts."""

from __future__ import annotations

from pydantic import Field

from drama_engine.schemas.common import DomainModel, NonEmptyString, PositiveEpisodeNumber


class EpisodeState(DomainModel):
    """State transition contract for one episode."""

    episode_number: PositiveEpisodeNumber
    starting_state: NonEmptyString
    new_information: NonEmptyString
    conflict: NonEmptyString
    reveal: NonEmptyString
    emotion_peak: NonEmptyString
    cliffhanger: NonEmptyString
    target_state: NonEmptyString


class PilotEpisode(DomainModel):
    """Pilot episode script contract."""

    episode_number: PositiveEpisodeNumber
    title: NonEmptyString
    state: EpisodeState
    script: NonEmptyString
    hook: NonEmptyString
    cliffhanger: NonEmptyString


class Pilot(DomainModel):
    """Multi-episode pilot contract."""

    story_title: NonEmptyString
    episodes: list[PilotEpisode] = Field(min_length=1)

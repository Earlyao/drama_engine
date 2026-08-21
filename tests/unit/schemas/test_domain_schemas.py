"""Tests for TASK-004 Pydantic domain schemas."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, cast
from uuid import uuid4

import pytest
from pydantic import ValidationError

from drama_engine.schemas import (
    AgentEvaluation,
    DramaDNA,
    EpisodeState,
    JuryDecision,
    JuryResult,
    Pilot,
    PilotEpisode,
    StoryCandidate,
    StoryGenerationInput,
)


def valid_dna_payload() -> dict[str, object]:
    """Return a valid DramaDNA payload."""

    return {
        "version": "v1",
        "hook": {
            "hook_type": "identity reversal",
            "hook_window_seconds": 10,
            "curiosity_gap": "Why does everyone recognize the stranger?",
            "opening_conflict": "A public accusation creates immediate pressure.",
        },
        "conflict": {
            "primary_engine": "status challenge",
            "secondary_engines": ["family pressure", "public humiliation"],
            "conflict_escalation": "Each win reveals a stronger opponent.",
        },
        "emotion": {
            "dominant_emotions": ["shame", "hope"],
            "emotional_sequence": ["shock", "resolve", "payoff"],
            "payoff_type": "vindication",
            "fatigue_risks": ["repeated humiliation"],
        },
        "reveal": {
            "reveal_types": ["hidden skill", "past relationship"],
            "reveal_frequency": "one per episode",
            "information_asymmetry": "audience knows slightly more than rival",
            "delayed_reveal_pattern": "answers arrive after a social cost",
        },
        "cliffhanger": {
            "cliffhanger_types": ["new witness", "unopened message"],
            "average_frequency": "episode ending",
            "unanswered_question_pattern": "each answer creates a more personal question",
        },
        "character": {
            "protagonist_archetype": "underestimated outsider",
            "antagonist_archetype": "status gatekeeper",
            "relationship_engine": "competing loyalties",
            "status_change_pattern": "low status to reluctant authority",
            "agency_pattern": "chooses direct action under pressure",
        },
        "production": {
            "typical_scene_count": 6,
            "typical_character_count": 5,
            "location_complexity": "low",
            "action_complexity": "low",
            "visual_dependencies": ["phone screen"],
        },
        "forbidden_elements": ["source names", "copied dialogue"],
        "confidence": 0.9,
    }


def valid_candidate_payload() -> dict[str, object]:
    """Return a valid StoryCandidate payload."""

    return {
        "title": "The Clockmaker's Promise",
        "logline": "A repair apprentice discovers each restored clock exposes a hidden debt.",
        "world": {
            "setting": "a dense old-city market",
            "social_environment": "craft guilds and ambitious developers",
            "time_period": "near future",
            "visual_identity": "brass mechanisms, neon rain, narrow workshops",
        },
        "protagonist": {
            "name": "Mira",
            "occupation": "clock repair apprentice",
            "apparent_identity": "quiet shop assistant",
            "real_identity": None,
            "motivation": "save the workshop that raised her",
            "hidden_agenda": "learn why her mentor vanished",
            "weakness": "avoids asking for help",
            "agency": "chooses risky repairs to reveal truths",
        },
        "characters": [
            {
                "name": "Jon",
                "role": "developer liaison",
                "motivation": "clear the district quickly",
                "relationship_to_protagonist": "childhood friend",
                "conflict_with_protagonist": "profits if the workshop closes",
            }
        ],
        "hidden_agenda": "The clocks preserve confessions from former owners.",
        "core_conflict": "Protecting the market means exposing people who need secrecy.",
        "mystery_engine": "Each repair reveals one incomplete confession.",
        "reveal_engine": "Reveals escalate from local secrets to the mentor's disappearance.",
        "emotion_engine": "Regret turns into public accountability and catharsis.",
        "episode_engine": "A new object arrives, revealing a new debt.",
        "production_constraints": {"max_locations": 4},
        "forbidden_source_elements": ["source character names"],
    }


def valid_pilot_payload() -> dict[str, object]:
    """Return a valid Pilot payload."""

    state = {
        "episode_number": 1,
        "starting_state": "Mira hides from public conflict.",
        "new_information": "A clock plays a recorded confession.",
        "conflict": "A customer demands the clock back before anyone hears it.",
        "reveal": "The confession names a market official.",
        "emotion_peak": "Mira chooses truth over safety.",
        "cliffhanger": "The next clock contains her mentor's voice.",
        "target_state": "Mira commits to solving the mentor mystery.",
    }
    return {
        "story_title": "The Clockmaker's Promise",
        "episodes": [
            {
                "episode_number": 1,
                "title": "The First Confession",
                "state": state,
                "script": "Synthetic pilot script fragment.",
                "hook": "A repaired clock speaks a stranger's apology.",
                "cliffhanger": "The mentor's voice asks Mira not to trust anyone.",
            }
        ],
    }


def test_valid_drama_dna() -> None:
    dna = DramaDNA.model_validate(valid_dna_payload())

    assert dna.version == "v1"
    assert dna.hook.hook_window_seconds == 10
    assert dna.production.typical_scene_count == 6


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("hook", "hook_window_seconds"), 0),
        (("hook", "hook_window_seconds"), 31),
        (("production", "typical_scene_count"), -1),
        (("production", "typical_character_count"), -1),
        (("confidence",), -0.01),
        (("confidence",), 1.01),
    ],
)
def test_invalid_drama_dna(path: tuple[str, ...], value: object) -> None:
    payload = valid_dna_payload()
    target: dict[str, Any] = payload
    for key in path[:-1]:
        target = cast(dict[str, Any], target[key])
    target[path[-1]] = value

    with pytest.raises(ValidationError):
        DramaDNA.model_validate(payload)


def test_valid_story_candidate() -> None:
    candidate = StoryCandidate.model_validate(valid_candidate_payload())

    assert candidate.title == "The Clockmaker's Promise"
    assert candidate.protagonist.real_identity is None
    assert len(candidate.characters) == 1


@pytest.mark.parametrize(
    "mutation",
    [
        lambda payload: payload.pop("title"),
        lambda payload: payload.update({"characters": []}),
        lambda payload: payload["world"].update({"setting": ""}),
        lambda payload: payload.update({"unexpected": "field"}),
    ],
)
def test_invalid_story_candidate(mutation: Callable[[dict[str, Any]], object]) -> None:
    payload = valid_candidate_payload()
    mutation(payload)

    with pytest.raises(ValidationError):
        StoryCandidate.model_validate(payload)


@pytest.mark.parametrize("score", [0, 10, 7.5])
def test_score_boundaries_pass(score: float) -> None:
    evaluation = AgentEvaluation(agent_type="HookJudge", score=score)

    assert evaluation.score == score


@pytest.mark.parametrize("score", [-0.1, 10.1])
def test_score_boundaries_fail(score: float) -> None:
    with pytest.raises(ValidationError):
        AgentEvaluation(agent_type="HookJudge", score=score)


@pytest.mark.parametrize("confidence", [0, 1, 0.5])
def test_confidence_boundaries_pass(confidence: float) -> None:
    payload = valid_dna_payload()
    payload["confidence"] = confidence

    assert DramaDNA.model_validate(payload).confidence == confidence


@pytest.mark.parametrize("candidate_count", [1, 10, 20])
def test_candidate_count_boundaries_pass(candidate_count: int) -> None:
    generation_input = StoryGenerationInput(
        dna=DramaDNA.model_validate(valid_dna_payload()), candidate_count=candidate_count
    )

    assert generation_input.candidate_count == candidate_count


@pytest.mark.parametrize("candidate_count", [0, 21])
def test_candidate_count_boundaries_fail(candidate_count: int) -> None:
    with pytest.raises(ValidationError):
        StoryGenerationInput(
            dna=DramaDNA.model_validate(valid_dna_payload()), candidate_count=candidate_count
        )


def test_story_generation_input_defaults_candidate_count() -> None:
    generation_input = StoryGenerationInput(dna=DramaDNA.model_validate(valid_dna_payload()))

    assert generation_input.candidate_count == 10
    assert generation_input.constraints == {}


@pytest.mark.parametrize("decision", list(JuryDecision))
def test_jury_decisions_pass(decision: JuryDecision) -> None:
    result = JuryResult(
        candidate_id=uuid4(),
        hook_score=10,
        novelty_score=9,
        emotion_score=8,
        production_score=7,
        retention_score=6,
        final_score=8,
        rank=1,
        decision=decision,
        revision_required=decision is JuryDecision.REVISION,
    )

    assert result.decision is decision


@pytest.mark.parametrize(
    "payload_update",
    [
        {"decision": "MAYBE"},
        {"rank": 0},
        {"final_score": 10.1},
        {"hook_score": -0.1},
    ],
)
def test_invalid_jury_result(payload_update: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "candidate_id": uuid4(),
        "hook_score": 10,
        "novelty_score": 9,
        "emotion_score": 8,
        "production_score": 7,
        "retention_score": 6,
        "final_score": 8,
        "rank": 1,
        "decision": "PASS",
        "revision_required": False,
    }
    payload.update(payload_update)

    with pytest.raises(ValidationError):
        JuryResult.model_validate(payload)


def test_episode_validation() -> None:
    pilot = Pilot.model_validate(valid_pilot_payload())

    assert pilot.episodes[0].episode_number == 1
    assert pilot.episodes[0].state.episode_number == 1

    with pytest.raises(ValidationError):
        EpisodeState(
            episode_number=0,
            starting_state="state",
            new_information="info",
            conflict="conflict",
            reveal="reveal",
            emotion_peak="peak",
            cliffhanger="cliff",
            target_state="target",
        )
    with pytest.raises(ValidationError):
        Pilot(story_title="Story", episodes=[])


def test_serialization_and_nested_uuid() -> None:
    candidate_id = uuid4()
    result = JuryResult(
        candidate_id=candidate_id,
        hook_score=10,
        novelty_score=9,
        emotion_score=8,
        production_score=7,
        retention_score=6,
        final_score=8,
        rank=1,
        decision=JuryDecision.PASS,
        revision_required=False,
    )

    dumped = result.model_dump(mode="json")
    dumped_json = result.model_dump_json()
    parsed = json.loads(dumped_json)

    assert dumped["candidate_id"] == str(candidate_id)
    assert parsed["candidate_id"] == str(candidate_id)
    assert parsed["decision"] == "PASS"
    assert Pilot.model_validate(valid_pilot_payload()).model_dump_json()


@pytest.mark.parametrize("schema", [DramaDNA, StoryCandidate, AgentEvaluation, JuryResult, Pilot])
def test_major_llm_facing_schemas_generate_json_schema(schema: type[object]) -> None:
    json_schema = schema.model_json_schema()  # type: ignore[attr-defined]

    assert json_schema["type"] == "object"
    assert "properties" in json_schema


def test_pilot_episode_state_must_match_episode_number() -> None:
    state = EpisodeState(
        episode_number=1,
        starting_state="state",
        new_information="info",
        conflict="conflict",
        reveal="reveal",
        emotion_peak="peak",
        cliffhanger="cliff",
        target_state="target",
    )
    episode = PilotEpisode(
        episode_number=1,
        title="Episode",
        state=state,
        script="Script",
        hook="Hook",
        cliffhanger="Cliffhanger",
    )

    assert episode.state.episode_number == episode.episode_number

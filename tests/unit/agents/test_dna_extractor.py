"""Unit tests for the Drama DNA extraction agent."""

from __future__ import annotations

import inspect
from typing import cast

import pytest

from drama_engine.agents import AgentInputError, DramaDNAExtractor
from drama_engine.llm import (
    FakeLLMClient,
    LLMRequestError,
    LLMValidationError,
    ModelRoute,
    ModelRouter,
    ModelTier,
)
from drama_engine.prompts import PromptRegistry
from drama_engine.schemas import DramaDNA


def valid_dna_payload() -> dict[str, object]:
    """Return a valid DramaDNA payload for deterministic fake LLM tests."""

    return {
        "version": "v1",
        "hook": {
            "hook_type": "social shock",
            "hook_window_seconds": 8,
            "curiosity_gap": "A public accusation creates a missing-cause question.",
            "opening_conflict": "Status is threatened before context is fully revealed.",
        },
        "conflict": {
            "primary_engine": "status reversal pressure",
            "secondary_engines": ["family obligation", "public distrust"],
            "conflict_escalation": "Each defensive choice reveals a larger social cost.",
        },
        "emotion": {
            "dominant_emotions": ["shock", "humiliation", "resolve"],
            "emotional_sequence": ["destabilization", "pressure", "countermove"],
            "payoff_type": "earned vindication",
            "fatigue_risks": ["repeated public shaming"],
        },
        "reveal": {
            "reveal_types": ["hidden competence", "withheld relationship context"],
            "reveal_frequency": "major reveal per episode",
            "information_asymmetry": "viewer and protagonist learn context before rivals do",
            "delayed_reveal_pattern": "reveal follows a costly misjudgment",
        },
        "cliffhanger": {
            "cliffhanger_types": ["new accusation", "unresolved witness"],
            "average_frequency": "episode ending",
            "unanswered_question_pattern": "each answer exposes a more personal threat",
        },
        "character": {
            "protagonist_archetype": "underestimated outsider",
            "antagonist_archetype": "status gatekeeper",
            "relationship_engine": "loyalty tested by public pressure",
            "status_change_pattern": "low-status perception to reluctant authority",
            "agency_pattern": "reactive defense becomes proactive investigation",
        },
        "production": {
            "typical_scene_count": 6,
            "typical_character_count": 5,
            "location_complexity": "low",
            "action_complexity": "low",
            "visual_dependencies": ["phone screen evidence"],
        },
        "forbidden_elements": ["distinctive names", "signature dialogue"],
        "confidence": 0.86,
    }


class RecordingModelRouter(ModelRouter):
    """ModelRouter test double that records route requests."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ModelTier | None]] = []

    def get_route(self, agent_type: str, tier: ModelTier | None = None) -> ModelRoute:
        self.calls.append((agent_type, tier))
        return ModelRoute(provider="fake", model="strong-test-model", tier=tier or ModelTier.STRONG)


class RecordingPromptRegistry(PromptRegistry):
    """PromptRegistry test double that records prompt requests."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def load(self, agent_type: str, version: str) -> str:
        self.calls.append((agent_type, version))
        return "You are a narrative systems analyst, not a summarizer."


def valid_script() -> str:
    """Return a small synthetic script-like input."""

    return (
        "Episode 1. A market apprentice is accused in public after a repair reveals "
        "a hidden recording. The crowd turns against her, her mentor is missing, and "
        "a developer pressures the shop to close before the next clock is opened."
    )


def build_extractor(
    llm_client: FakeLLMClient,
) -> tuple[DramaDNAExtractor, RecordingModelRouter, RecordingPromptRegistry]:
    """Build the extractor with recording dependencies."""

    router = RecordingModelRouter()
    prompts = RecordingPromptRegistry()
    extractor = DramaDNAExtractor(
        llm_client=llm_client,
        model_router=router,
        prompt_registry=prompts,
    )
    return extractor, router, prompts


@pytest.mark.asyncio
async def test_valid_script_produces_drama_dna() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))

    result = await extractor.extract(valid_script())

    assert isinstance(result, DramaDNA)
    assert result.hook.hook_window_seconds == 8
    assert result.confidence == 0.86


@pytest.mark.parametrize("script", ["", "   \n\t  "])
@pytest.mark.asyncio
async def test_empty_or_whitespace_script_is_rejected(script: str) -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))

    with pytest.raises(AgentInputError):
        await extractor.extract(script)


@pytest.mark.asyncio
async def test_obviously_malformed_script_is_rejected() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))

    with pytest.raises(AgentInputError, match="malformed"):
        await extractor.extract("???")


@pytest.mark.asyncio
async def test_context_limit_failure_is_clear() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))
    limited = DramaDNAExtractor(
        llm_client=extractor.llm_client,
        model_router=extractor.model_router,
        prompt_registry=extractor.prompt_registry,
        max_script_chars=10,
    )

    with pytest.raises(AgentInputError, match="context limit"):
        await limited.extract(valid_script())


@pytest.mark.asyncio
async def test_malformed_model_output_is_rejected() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([{"version": "v1"}]))

    with pytest.raises(LLMValidationError):
        await extractor.extract(valid_script())


@pytest.mark.asyncio
async def test_model_routing_is_invoked() -> None:
    extractor, router, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))

    await extractor.extract(valid_script())

    assert router.calls == [("drama_dna_extractor", ModelTier.STRONG)]


@pytest.mark.asyncio
async def test_correct_prompt_version_is_requested() -> None:
    extractor, _, prompts = build_extractor(FakeLLMClient([valid_dna_payload()]))

    await extractor.extract(valid_script())

    assert prompts.calls == [("drama_dna_extractor", "v1")]


@pytest.mark.asyncio
async def test_llm_request_contains_schema_model_and_metadata() -> None:
    llm = FakeLLMClient([valid_dna_payload()])
    extractor, _, _ = build_extractor(llm)

    result = await extractor.extract_result(valid_script())

    request = llm.requests[0]
    assert request["output_schema"] == "DramaDNA"
    assert request["model"] == "strong-test-model"
    assert request["metadata"]["agent_type"] == "drama_dna_extractor"
    assert request["metadata"]["prompt_version"] == "v1"
    assert result.provider == "fake"
    assert result.model == "strong-test-model"


@pytest.mark.asyncio
async def test_no_database_calls_occur_inside_agent() -> None:
    import drama_engine.agents.dna_extractor as dna_extractor

    source = inspect.getsource(dna_extractor)

    assert "drama_engine.db" not in source
    assert "Repository" not in source


@pytest.mark.asyncio
async def test_llm_errors_propagate_as_internal_errors() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([]))

    with pytest.raises(LLMRequestError):
        await extractor.extract(valid_script())


def test_extractor_conforms_to_agent_protocol_shape() -> None:
    extractor, _, _ = build_extractor(FakeLLMClient([valid_dna_payload()]))

    assert callable(extractor.run)
    assert cast(object, extractor.llm_client) is not None

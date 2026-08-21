"""Opt-in integration test for the DramaDNAExtractor with a live LLM."""

from __future__ import annotations

import os

import pytest

from drama_engine.agents import DramaDNAExtractor
from drama_engine.config.settings import Settings
from drama_engine.llm import ModelRouter, OpenAIResponsesLLMClient
from drama_engine.prompts import PromptRegistry
from drama_engine.schemas import DramaDNA


@pytest.mark.llm
@pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="OPENAI_API_KEY is not set")
@pytest.mark.asyncio
async def test_dna_extractor_live_llm_synthetic_script() -> None:
    settings = Settings(
        OPENAI_API_KEY=os.getenv("OPENAI_API_KEY", ""),
        LLM_STRONG_MODEL=os.getenv("DEFAULT_MODEL", "gpt-4.1-mini"),
        LLM_STANDARD_MODEL=os.getenv("DEFAULT_MODEL", "gpt-4.1-mini"),
        LLM_CHEAP_MODEL=os.getenv("DEFAULT_MODEL", "gpt-4.1-mini"),
    )
    extractor = DramaDNAExtractor(
        llm_client=OpenAIResponsesLLMClient(settings=settings),
        model_router=ModelRouter(settings=settings),
        prompt_registry=PromptRegistry(),
    )
    synthetic_script = (
        "Episode 1: A young repair apprentice opens her failing clock shop and finds a "
        "customer demanding a refund. When she fixes the clock, it plays a confession "
        "from a missing official. The market crowd turns on her, a developer pressures "
        "her to close, and the final clock on the shelf begins ticking by itself."
    )

    result = await extractor.extract(synthetic_script)

    assert isinstance(result, DramaDNA)
    assert 0 <= result.confidence <= 1
    assert result.hook.hook_type
    assert result.conflict.primary_engine
    assert result.emotion.emotional_sequence
    assert result.reveal.reveal_types
    assert result.cliffhanger.cliffhanger_types
    assert result.character.protagonist_archetype
    assert result.production.typical_scene_count >= 0

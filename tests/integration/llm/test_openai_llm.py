"""Opt-in integration test for the OpenAI LLM provider."""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

from drama_engine.llm import OpenAIResponsesLLMClient


class IntegrationOutput(BaseModel):
    """Small schema for live structured-output checks."""

    answer: str


@pytest.mark.llm
@pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="OPENAI_API_KEY is not set")
@pytest.mark.asyncio
async def test_openai_structured_output_integration() -> None:
    client = OpenAIResponsesLLMClient()

    result = await client.generate_structured(
        system_prompt="Return concise structured data only.",
        user_prompt="Set answer to pong.",
        output_schema=IntegrationOutput,
        model=os.getenv("DEFAULT_MODEL", "gpt-4.1-mini"),
    )

    assert result.parsed_output.answer

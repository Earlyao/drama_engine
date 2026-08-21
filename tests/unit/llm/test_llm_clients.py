"""Unit tests for provider-agnostic LLM clients."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel, Field, SecretStr

from drama_engine.config.settings import Settings
from drama_engine.llm import (
    FakeLLMClient,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
    LLMValidationError,
    OpenAIResponsesLLMClient,
)


class SimpleOutput(BaseModel):
    """Simple structured output for LLM tests."""

    answer: str
    score: int = Field(ge=0, le=10)


class FakeResponsesResource:
    """Fake OpenAI responses resource."""

    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.calls = 0
        self.last_kwargs: dict[str, Any] | None = None

    async def parse(self, **kwargs: Any) -> Any:
        self.calls += 1
        self.last_kwargs = kwargs
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeSDKClient:
    """Fake OpenAI SDK client with responses.parse."""

    def __init__(self, outcomes: list[Any]) -> None:
        self.responses = FakeResponsesResource(outcomes)


def response(
    parsed: Any,
    *,
    input_tokens: int | None = 11,
    output_tokens: int | None = 7,
    request_id: str = "req_test",
) -> SimpleNamespace:
    """Build a fake SDK response."""

    usage = None
    if input_tokens is not None or output_tokens is not None:
        usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    return SimpleNamespace(
        output_parsed=parsed,
        usage=usage,
        id="resp_test",
        _request_id=request_id,
    )


def settings() -> Settings:
    """Return settings with placeholder OpenAI configuration."""

    return Settings(
        OPENAI_API_KEY="sk-placeholder",
        LLM_REQUEST_TIMEOUT_SECONDS=1,
        LLM_MAX_RETRIES=2,
    )


@pytest.mark.asyncio
async def test_successful_structured_response() -> None:
    sdk = FakeSDKClient([response(SimpleOutput(answer="ok", score=9))])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk)

    result = await client.generate_structured(
        system_prompt="system",
        user_prompt="user",
        output_schema=SimpleOutput,
        model="test-model",
        metadata={"run": "unit"},
    )

    assert result.parsed_output == SimpleOutput(answer="ok", score=9)
    assert result.provider == "openai"
    assert result.model == "test-model"
    assert result.request_id == "req_test"
    assert sdk.responses.last_kwargs is not None
    assert sdk.responses.last_kwargs["text_format"] is SimpleOutput
    assert sdk.responses.last_kwargs["model"] == "test-model"


@pytest.mark.asyncio
async def test_schema_validation_failure() -> None:
    sdk = FakeSDKClient([response({"answer": "bad", "score": 11})])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk)

    with pytest.raises(LLMValidationError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="test-model",
        )


@pytest.mark.asyncio
async def test_timeout_mapping() -> None:
    sdk = FakeSDKClient([TimeoutError("secret-free timeout")])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk, max_retries=0)

    with pytest.raises(LLMTimeoutError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="test-model",
        )


@pytest.mark.asyncio
async def test_rate_limit_mapping() -> None:
    class RateLimitError(Exception):
        status_code = 429

    sdk = FakeSDKClient([RateLimitError("rate limited")])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk, max_retries=0)

    with pytest.raises(LLMRateLimitError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="test-model",
        )


@pytest.mark.asyncio
async def test_configuration_error() -> None:
    client = OpenAIResponsesLLMClient(settings=Settings(OPENAI_API_KEY=""))

    with pytest.raises(LLMConfigurationError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="test-model",
        )


@pytest.mark.asyncio
async def test_retry_behavior_for_transient_errors() -> None:
    sdk = FakeSDKClient([TimeoutError("temporary"), response(SimpleOutput(answer="ok", score=8))])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk, max_retries=1)

    result = await client.generate_structured(
        system_prompt="system",
        user_prompt="user",
        output_schema=SimpleOutput,
        model="test-model",
    )

    assert result.parsed_output.score == 8
    assert sdk.responses.calls == 2


@pytest.mark.asyncio
async def test_non_retryable_request_error() -> None:
    class BadRequestError(Exception):
        status_code = 400

    sdk = FakeSDKClient([BadRequestError("invalid request")])
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk, max_retries=2)

    with pytest.raises(LLMRequestError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="test-model",
        )
    assert sdk.responses.calls == 1


@pytest.mark.asyncio
async def test_token_usage_extraction() -> None:
    sdk = FakeSDKClient(
        [response(SimpleOutput(answer="ok", score=9), input_tokens=123, output_tokens=45)]
    )
    client = OpenAIResponsesLLMClient(settings=settings(), sdk_client=sdk)

    result = await client.generate_structured(
        system_prompt="system",
        user_prompt="user",
        output_schema=SimpleOutput,
        model="test-model",
    )

    assert result.input_tokens == 123
    assert result.output_tokens == 45


@pytest.mark.asyncio
async def test_fake_client_validates_and_returns_metadata() -> None:
    fake = FakeLLMClient(responses=[{"answer": "fake", "score": 10}])

    result = await fake.generate_structured(
        system_prompt="system",
        user_prompt="user",
        output_schema=SimpleOutput,
        model="fake-model",
        metadata={"case": "unit"},
    )

    assert result.parsed_output.answer == "fake"
    assert result.provider == "fake"
    assert result.model == "fake-model"
    assert fake.requests[0]["metadata"] == {"case": "unit"}


@pytest.mark.asyncio
async def test_fake_client_validation_failure() -> None:
    fake = FakeLLMClient(responses=[{"answer": "fake", "score": -1}])

    with pytest.raises(LLMValidationError):
        await fake.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="fake-model",
        )


def test_model_and_provider_metadata() -> None:
    result = response(SimpleOutput(answer="ok", score=1))
    assert OpenAIResponsesLLMClient._extract_request_id(result) == "req_test"
    assert OpenAIResponsesLLMClient._extract_usage(result) == (11, 7)


@pytest.mark.asyncio
async def test_no_secret_leakage_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret = "sk-secret-value"
    configured = Settings(OPENAI_API_KEY=SecretStr(secret), LLM_REQUEST_TIMEOUT_SECONDS=1)
    sdk = FakeSDKClient([response(SimpleOutput(answer="ok", score=9))])
    client = OpenAIResponsesLLMClient(settings=configured, sdk_client=sdk)

    with caplog.at_level(logging.INFO):
        await client.generate_structured(
            system_prompt="do not log this source material",
            user_prompt="do not log this generated script",
            output_schema=SimpleOutput,
            model="test-model",
        )

    logs = caplog.text
    assert secret not in logs
    assert "do not log this source material" not in logs
    assert "do not log this generated script" not in logs


class FakeChatCompletionsResource:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.last_kwargs: dict[str, Any] | None = None
        self.calls = 0

    async def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        self.last_kwargs = kwargs
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeChatResource:
    def __init__(self, outcomes: list[Any]) -> None:
        self.completions = FakeChatCompletionsResource(outcomes)


class FakeDeepSeekSDKClient:
    def __init__(self, outcomes: list[Any]) -> None:
        self.chat = FakeChatResource(outcomes)


def chat_response(content: str) -> SimpleNamespace:
    message = SimpleNamespace(content=content)
    choice = SimpleNamespace(message=message)
    usage = SimpleNamespace(prompt_tokens=13, completion_tokens=17)
    return SimpleNamespace(choices=[choice], usage=usage, id="chatcmpl_test")


@pytest.mark.asyncio
async def test_deepseek_chat_structured_response() -> None:
    from drama_engine.llm.deepseek_client import DeepSeekChatLLMClient

    sdk = FakeDeepSeekSDKClient([chat_response('{"answer":"好","score":8}')])
    client = DeepSeekChatLLMClient(
        settings=Settings(DEEPSEEK_API_KEY="ds-placeholder"), sdk_client=sdk
    )

    result = await client.generate_structured(
        system_prompt="系统",
        user_prompt="用户",
        output_schema=SimpleOutput,
        model="deepseek-chat",
    )

    assert result.provider == "deepseek"
    assert result.model == "deepseek-chat"
    assert result.parsed_output == SimpleOutput(answer="好", score=8)
    assert result.input_tokens == 13
    assert result.output_tokens == 17
    assert sdk.chat.completions.last_kwargs is not None
    assert sdk.chat.completions.last_kwargs["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_deepseek_configuration_error() -> None:
    from drama_engine.llm.deepseek_client import DeepSeekChatLLMClient

    client = DeepSeekChatLLMClient(settings=Settings(DEEPSEEK_API_KEY=""))

    with pytest.raises(LLMConfigurationError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="deepseek-chat",
        )


@pytest.mark.asyncio
async def test_deepseek_invalid_json_validation_error() -> None:
    from drama_engine.llm.deepseek_client import DeepSeekChatLLMClient

    sdk = FakeDeepSeekSDKClient([chat_response("not-json")])
    client = DeepSeekChatLLMClient(
        settings=Settings(DEEPSEEK_API_KEY="ds-placeholder"), sdk_client=sdk
    )

    with pytest.raises(LLMValidationError):
        await client.generate_structured(
            system_prompt="system",
            user_prompt="user",
            output_schema=SimpleOutput,
            model="deepseek-chat",
        )

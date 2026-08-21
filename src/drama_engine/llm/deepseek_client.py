"""DeepSeek OpenAI-compatible Chat Completions LLM client."""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import re
import time
from typing import Any, TypeVar

from pydantic import BaseModel, SecretStr

from drama_engine.config.settings import Settings, get_settings
from drama_engine.llm.base import (
    LLMClient,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRequestError,
    LLMResult,
    LLMTimeoutError,
    LLMValidationError,
)
from drama_engine.llm.structured_output import validate_structured_output

TModel = TypeVar("TModel", bound=BaseModel)
logger = logging.getLogger(__name__)


class DeepSeekChatLLMClient(LLMClient):
    """DeepSeek-backed structured-output client using OpenAI-compatible chat completions."""

    provider = "deepseek"

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        sdk_client: Any | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._sdk_client = sdk_client
        self._timeout_seconds = timeout_seconds or self._settings.llm_request_timeout_seconds
        self._max_retries = self._settings.llm_max_retries if max_retries is None else max_retries

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[TModel],
        model: str,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResult[TModel]:
        """Generate JSON text and validate it against a Pydantic schema."""

        if not model.strip():
            raise LLMConfigurationError("model must not be empty")
        client = self._get_client()
        attempts = self._max_retries + 1
        last_error: LLMRequestError | None = None
        for attempt in range(attempts):
            start = time.perf_counter()
            try:
                response = await self._call_chat_completion(
                    client=client,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    output_schema=output_schema,
                    model=model,
                )
                latency_ms = int((time.perf_counter() - start) * 1000)
                content = self._extract_message_content(response)
                parsed = validate_structured_output(_json_from_text(content), output_schema)
                input_tokens, output_tokens = self._extract_usage(response)
                request_id = self._extract_request_id(response)
                logger.info(
                    "llm_request_completed",
                    extra={
                        "provider": self.provider,
                        "model": model,
                        "latency_ms": latency_ms,
                        "status": "succeeded",
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                    },
                )
                return LLMResult(
                    parsed_output=parsed,
                    model=model,
                    provider=self.provider,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    request_id=request_id,
                    raw_metadata={
                        "response_id": getattr(response, "id", None),
                        "metadata": metadata or {},
                    },
                )
            except LLMValidationError:
                raise
            except Exception as exc:
                mapped = self._map_provider_error(exc)
                if not self._is_retryable(mapped) or attempt == attempts - 1:
                    raise mapped from exc
                last_error = mapped
                await asyncio.sleep(min(0.1 * (attempt + 1), 0.5))
        if last_error is not None:
            raise last_error
        raise LLMRequestError("LLM request failed")

    def _get_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        api_key = self._settings.deepseek_api_key
        if api_key is None or not api_key.get_secret_value():
            raise LLMConfigurationError("DEEPSEEK_API_KEY is required for DeepSeek LLM requests")
        self._sdk_client = self._build_sdk_client(api_key)
        return self._sdk_client

    def _build_sdk_client(self, api_key: SecretStr) -> Any:
        try:
            openai_module = importlib.import_module("openai")
            async_client_class = openai_module.AsyncOpenAI
        except (ImportError, AttributeError) as exc:
            raise LLMConfigurationError(
                "The openai package is required for DeepSeek requests"
            ) from exc
        return async_client_class(
            api_key=api_key.get_secret_value(),
            base_url=self._settings.deepseek_base_url,
            timeout=self._timeout_seconds,
            max_retries=0,
        )

    async def _call_chat_completion(
        self,
        *,
        client: Any,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[TModel],
        model: str,
    ) -> Any:
        schema_json = json.dumps(output_schema.model_json_schema(), ensure_ascii=False)
        structured_prompt = (
            f"{user_prompt}\n\n"
            "请只输出一个严格 JSON 对象，不要 Markdown，不要解释。"
            f"JSON 必须符合这个 schema: {schema_json}"
        )
        return await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": structured_prompt},
            ],
            response_format={"type": "json_object"},
            timeout=self._timeout_seconds,
        )

    @staticmethod
    def _extract_message_content(response: Any) -> str:
        choices = getattr(response, "choices", None) or []
        if not choices:
            raise LLMValidationError("DeepSeek response did not include choices")
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            raise LLMValidationError("DeepSeek response did not include message content")
        return content

    @staticmethod
    def _extract_usage(response: Any) -> tuple[int | None, int | None]:
        usage = getattr(response, "usage", None)
        if usage is None:
            return None, None
        return getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)

    @staticmethod
    def _extract_request_id(response: Any) -> str | None:
        value = getattr(response, "id", None) or getattr(response, "request_id", None)
        return str(value) if value is not None else None

    @staticmethod
    def _map_provider_error(exc: Exception) -> LLMRequestError:
        name = exc.__class__.__name__.lower()
        status_code = getattr(exc, "status_code", None)
        if isinstance(exc, TimeoutError) or "timeout" in name:
            return LLMTimeoutError("LLM request timed out")
        if status_code == 429 or "ratelimit" in name or "rate_limit" in name:
            return LLMRateLimitError("LLM provider rate limit reached")
        if status_code is not None and 500 <= int(status_code) <= 599:
            return LLMRequestError("LLM provider temporary server error")
        return LLMRequestError("LLM provider request failed")

    @staticmethod
    def _is_retryable(error: LLMRequestError) -> bool:
        return isinstance(error, (LLMTimeoutError, LLMRateLimitError)) or "temporary" in str(error)


def _json_from_text(text: str) -> Any:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        return json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise LLMValidationError("DeepSeek response was not valid JSON") from exc

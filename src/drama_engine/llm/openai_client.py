"""OpenAI Responses API implementation of the LLMClient abstraction."""

from __future__ import annotations

import asyncio
import importlib
import logging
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


class OpenAIResponsesLLMClient(LLMClient):
    """OpenAI-backed structured output client using the Responses API."""

    provider = "openai"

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
        """Generate a structured response and validate it with Pydantic."""

        if not model.strip():
            raise LLMConfigurationError("model must not be empty")

        client = self._get_client()
        attempts = self._max_retries + 1
        last_error: LLMRequestError | None = None
        for attempt in range(attempts):
            start = time.perf_counter()
            try:
                response = await self._call_responses_parse(
                    client=client,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    output_schema=output_schema,
                    model=model,
                    metadata=metadata or {},
                )
                latency_ms = int((time.perf_counter() - start) * 1000)
                parsed = validate_structured_output(
                    self._extract_parsed_output(response), output_schema
                )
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
                logger.info(
                    "llm_request_completed",
                    extra={
                        "provider": self.provider,
                        "model": model,
                        "status": "validation_failed",
                    },
                )
                raise
            except Exception as exc:
                mapped = self._map_provider_error(exc)
                if not self._is_retryable(mapped) or attempt == attempts - 1:
                    logger.info(
                        "llm_request_completed",
                        extra={"provider": self.provider, "model": model, "status": "failed"},
                    )
                    raise mapped from exc
                last_error = mapped
                await asyncio.sleep(min(0.1 * (attempt + 1), 0.5))

        if last_error is not None:
            raise last_error
        raise LLMRequestError("LLM request failed")

    def _get_client(self) -> Any:
        """Return an injected or lazily initialized OpenAI SDK client."""

        if self._sdk_client is not None:
            return self._sdk_client
        api_key = self._settings.openai_api_key
        if api_key is None or not api_key.get_secret_value():
            raise LLMConfigurationError("OPENAI_API_KEY is required for OpenAI LLM requests")
        self._sdk_client = self._build_sdk_client(api_key)
        return self._sdk_client

    def _build_sdk_client(self, api_key: SecretStr) -> Any:
        """Import and initialize the OpenAI SDK only when needed."""

        try:
            openai_module = importlib.import_module("openai")
            async_client_class = openai_module.AsyncOpenAI
        except (ImportError, AttributeError) as exc:
            raise LLMConfigurationError(
                "The openai package is required for OpenAI LLM requests"
            ) from exc
        return async_client_class(
            api_key=api_key.get_secret_value(),
            timeout=self._timeout_seconds,
            max_retries=0,
        )

    async def _call_responses_parse(
        self,
        *,
        client: Any,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[TModel],
        model: str,
        metadata: dict[str, Any],
    ) -> Any:
        """Call the OpenAI Responses parse helper."""

        return await client.responses.parse(
            model=model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            text_format=output_schema,
            metadata=metadata or None,
            timeout=self._timeout_seconds,
        )

    def _map_provider_error(self, exc: Exception) -> LLMRequestError:
        """Translate provider-specific errors into internal error types."""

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
        """Return whether an internal error is transient enough to retry."""

        return isinstance(error, (LLMTimeoutError, LLMRateLimitError)) or "temporary" in str(error)

    @staticmethod
    def _extract_parsed_output(response: Any) -> Any:
        """Extract parsed structured output from OpenAI SDK response shapes."""

        if hasattr(response, "output_parsed"):
            return response.output_parsed
        output = getattr(response, "output", None)
        if output:
            for item in output:
                for content in getattr(item, "content", []) or []:
                    if hasattr(content, "parsed"):
                        return content.parsed
        raise LLMValidationError("OpenAI response did not include parsed structured output")

    @staticmethod
    def _extract_usage(response: Any) -> tuple[int | None, int | None]:
        """Extract token usage if the provider response exposes it."""

        usage = getattr(response, "usage", None)
        if usage is None:
            return None, None
        return getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None)

    @staticmethod
    def _extract_request_id(response: Any) -> str | None:
        """Extract a provider request/response identifier without exposing raw objects."""

        request_id = getattr(response, "_request_id", None) or getattr(response, "request_id", None)
        if request_id is None:
            request_id = getattr(response, "id", None)
        return str(request_id) if request_id is not None else None

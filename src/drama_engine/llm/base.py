"""Provider-agnostic LLM client abstractions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

TModel = TypeVar("TModel", bound=BaseModel)


@dataclass(frozen=True)
class LLMResult(Generic[TModel]):
    """Provider-independent result returned to agents and services."""

    parsed_output: TModel
    model: str
    provider: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None
    request_id: str | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    """Base class for internal LLM errors."""


class LLMConfigurationError(LLMError):
    """Raised when the LLM client is not configured correctly."""


class LLMRequestError(LLMError):
    """Raised for non-transient provider request failures."""


class LLMRateLimitError(LLMRequestError):
    """Raised when a provider rate limit is reached."""


class LLMTimeoutError(LLMRequestError):
    """Raised when a provider request times out."""


class LLMValidationError(LLMError):
    """Raised when provider output does not match the requested schema."""


class LLMClient(ABC):
    """Small public interface all future agents should depend on."""

    @abstractmethod
    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[TModel],
        model: str,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResult[TModel]:
        """Generate and validate a structured Pydantic output."""

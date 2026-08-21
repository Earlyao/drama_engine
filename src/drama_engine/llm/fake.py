"""Deterministic fake LLM client for unit tests."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, TypeVar
from uuid import uuid4

from pydantic import BaseModel

from drama_engine.llm.base import LLMClient, LLMRequestError, LLMResult
from drama_engine.llm.structured_output import validate_structured_output

TModel = TypeVar("TModel", bound=BaseModel)


class FakeLLMClient(LLMClient):
    """Fake client that returns deterministic structured responses."""

    def __init__(self, responses: Iterable[BaseModel | dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_schema: type[TModel],
        model: str,
        metadata: dict[str, Any] | None = None,
    ) -> LLMResult[TModel]:
        """Return the next deterministic response validated against output_schema."""

        self.requests.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "output_schema": output_schema.__name__,
                "model": model,
                "metadata": metadata or {},
            }
        )
        if not self._responses:
            raise LLMRequestError("FakeLLMClient has no responses remaining")

        parsed = validate_structured_output(self._responses.pop(0), output_schema)
        return LLMResult(
            parsed_output=parsed,
            model=model,
            provider="fake",
            request_id=str(uuid4()),
            raw_metadata={"fake": True, "metadata": metadata or {}},
        )

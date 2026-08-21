"""Helpers for validating structured LLM outputs."""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from drama_engine.llm.base import LLMValidationError

TModel = TypeVar("TModel", bound=BaseModel)


def validate_structured_output(value: Any, output_schema: type[TModel]) -> TModel:
    """Validate provider output against the requested Pydantic schema."""

    try:
        if isinstance(value, output_schema):
            return output_schema.model_validate(value.model_dump())
        return output_schema.model_validate(value)
    except ValidationError as exc:
        raise LLMValidationError("LLM output failed schema validation") from exc


def json_schema_for_output(output_schema: type[BaseModel]) -> dict[str, Any]:
    """Return a JSON Schema for a Pydantic structured-output model."""

    schema = output_schema.model_json_schema()
    return {
        "name": output_schema.__name__,
        "schema": schema,
        "strict": True,
    }

"""Unit tests for centralized model routing."""

from __future__ import annotations

import inspect

import pytest
from pydantic import ValidationError

from drama_engine.config.settings import Settings
from drama_engine.llm.model_router import (
    DEFAULT_AGENT_TIER_MAP,
    ModelRoute,
    ModelRouteConfigurationError,
    ModelRouter,
    ModelTier,
    UnknownModelTierError,
)


def router_settings(
    *,
    cheap: str | None = "cheap-model",
    standard: str | None = "standard-model",
    strong: str | None = "strong-model",
    provider: str = "openai",
) -> Settings:
    """Build settings for deterministic router tests."""

    return Settings(
        LLM_PROVIDER=provider,
        LLM_CHEAP_MODEL=cheap or "",
        LLM_STANDARD_MODEL=standard or "",
        LLM_STRONG_MODEL=strong or "",
    )


def test_default_route_uses_default_tier_for_unknown_agent() -> None:
    router = ModelRouter(settings=router_settings(), default_tier=ModelTier.STANDARD)

    route = router.get_route("unknown_agent")

    assert route == ModelRoute(provider="openai", model="standard-model", tier=ModelTier.STANDARD)


def test_agent_specific_route() -> None:
    router = ModelRouter(settings=router_settings())

    route = router.get_route("production_judge")

    assert route.tier is ModelTier.CHEAP
    assert route.model == "cheap-model"
    assert DEFAULT_AGENT_TIER_MAP["production_judge"] is ModelTier.CHEAP


def test_explicit_tier_override() -> None:
    router = ModelRouter(settings=router_settings())

    route = router.get_route("production_judge", tier=ModelTier.STRONG)

    assert route.tier is ModelTier.STRONG
    assert route.model == "strong-model"


def test_unknown_agent_fallback() -> None:
    router = ModelRouter(settings=router_settings(), default_tier=ModelTier.CHEAP)

    route = router.get_route("experimental_agent")

    assert route.tier is ModelTier.CHEAP
    assert route.model == "cheap-model"


def test_missing_model_configuration() -> None:
    router = ModelRouter(settings=router_settings(standard=None))

    with pytest.raises(ModelRouteConfigurationError, match="standard"):
        router.get_route("unknown_agent")


def test_route_metadata() -> None:
    route = ModelRouter(settings=router_settings()).get_route("novelty_judge")

    assert route.provider == "openai"
    assert route.model == "strong-model"
    assert route.tier is ModelTier.STRONG


def test_no_hardcoded_vendor_sdk_dependency() -> None:
    import drama_engine.llm.model_router as model_router

    source = inspect.getsource(model_router)

    assert "AsyncOpenAI" not in source
    assert "import openai" not in source


def test_unknown_tier_rejected() -> None:
    router = ModelRouter(settings=router_settings())

    with pytest.raises(UnknownModelTierError):
        router.get_route("production_judge", tier="strong")  # type: ignore[arg-type]


def test_empty_model_route_rejected() -> None:
    with pytest.raises(ModelRouteConfigurationError):
        ModelRoute(provider="openai", model="", tier=ModelTier.CHEAP)


def test_invalid_provider_configuration_rejected() -> None:
    with pytest.raises(ValidationError):
        router_settings(provider="")

    with pytest.raises(ValidationError):
        router_settings(provider="anthropic")

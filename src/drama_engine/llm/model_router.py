"""Centralized model routing for future agents."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from drama_engine.config.settings import Settings, get_settings


class ModelRoutingError(ValueError):
    """Base error for model routing failures."""


class ModelRouteConfigurationError(ModelRoutingError):
    """Raised when model routing configuration is invalid or incomplete."""


class UnknownModelTierError(ModelRoutingError):
    """Raised when a requested tier is not a ModelTier."""


class ModelTier(Enum):
    """Supported model capability/cost tiers."""

    CHEAP = "cheap"
    STANDARD = "standard"
    STRONG = "strong"


@dataclass(frozen=True)
class ModelRoute:
    """Provider-independent route metadata for an LLM request."""

    provider: str
    model: str
    tier: ModelTier

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ModelRouteConfigurationError("LLM provider must not be empty")
        if not self.model.strip():
            raise ModelRouteConfigurationError("LLM model name must not be empty")


DEFAULT_AGENT_TIER_MAP: Mapping[str, ModelTier] = MappingProxyType(
    {
        "drama_dna_extractor": ModelTier.STRONG,
        "story_generator": ModelTier.STANDARD,
        "hook_judge": ModelTier.STANDARD,
        "novelty_judge": ModelTier.STRONG,
        "emotion_judge": ModelTier.STANDARD,
        "production_judge": ModelTier.CHEAP,
        "retention_judge": ModelTier.STRONG,
        "jury": ModelTier.STRONG,
        "reviser": ModelTier.STRONG,
        "pilot_generator": ModelTier.STANDARD,
    }
)


class ModelRouter:
    """Select configured provider/model routes for agent tasks."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        default_tier: ModelTier = ModelTier.STANDARD,
        agent_tier_map: Mapping[str, ModelTier] | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._default_tier = self._coerce_tier(default_tier)
        self._agent_tier_map = dict(agent_tier_map or DEFAULT_AGENT_TIER_MAP)

    def get_route(self, agent_type: str, tier: ModelTier | None = None) -> ModelRoute:
        """Return the configured model route for an agent or explicit tier override."""

        if not agent_type.strip():
            raise ModelRoutingError("agent_type must not be empty")
        selected_tier = (
            self._coerce_tier(tier) if tier is not None else self._tier_for_agent(agent_type)
        )
        model = self._model_for_tier(selected_tier)
        provider = self._settings.llm_provider
        return ModelRoute(provider=provider, model=model, tier=selected_tier)

    def _tier_for_agent(self, agent_type: str) -> ModelTier:
        """Return an agent-specific tier or the default tier."""

        key = agent_type.strip().lower()
        return self._agent_tier_map.get(key, self._default_tier)

    def _model_for_tier(self, tier: ModelTier) -> str:
        """Return the configured model name for a tier."""

        model_by_tier = {
            ModelTier.CHEAP: self._settings.llm_cheap_model,
            ModelTier.STANDARD: self._settings.llm_standard_model,
            ModelTier.STRONG: self._settings.llm_strong_model,
        }
        model = model_by_tier[tier]
        if model is None or not model.strip():
            raise ModelRouteConfigurationError(f"No model configured for tier {tier.value}")
        return model

    @staticmethod
    def _coerce_tier(tier: ModelTier) -> ModelTier:
        """Validate a runtime model tier value."""

        if not isinstance(tier, ModelTier):
            raise UnknownModelTierError("tier must be an instance of ModelTier")
        return tier

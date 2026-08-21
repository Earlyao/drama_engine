"""Factory for configured public web search providers."""

from __future__ import annotations

from drama_engine.config.settings import Settings, get_settings
from drama_engine.discovery.search import (
    BraveSearchProvider,
    MockSearchProvider,
    SearchProvider,
    SearchProviderConfigurationError,
    TavilySearchProvider,
)

SUPPORTED_SEARCH_PROVIDERS = {"mock", "brave", "tavily"}
BRAVE_DEFAULT_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"


def create_search_provider(settings: Settings | None = None) -> SearchProvider:
    """Create the explicitly configured SearchProvider."""

    config = settings or get_settings()
    provider_name = config.web_search_provider
    if provider_name is None:
        raise SearchProviderConfigurationError(
            "Web discovery requires a configured SearchProvider."
        )
    if provider_name not in SUPPORTED_SEARCH_PROVIDERS:
        raise SearchProviderConfigurationError(
            f"Unsupported SearchProvider configured: {provider_name}"
        )
    if provider_name == "mock":
        return MockSearchProvider()
    if provider_name == "brave":
        return BraveSearchProvider(
            api_key=config.web_search_api_key,
            endpoint=config.web_search_endpoint,
            timeout_seconds=config.web_search_timeout_seconds,
            max_retries=config.web_search_max_retries,
        )

    endpoint = config.web_search_endpoint
    if endpoint == BRAVE_DEFAULT_ENDPOINT:
        endpoint = TavilySearchProvider.default_endpoint
    return TavilySearchProvider(
        api_key=config.web_search_api_key or config.tavily_api_key,
        endpoint=endpoint,
        timeout_seconds=config.web_search_timeout_seconds,
        max_retries=config.web_search_max_retries,
    )


def effective_search_endpoint(settings: Settings | None = None) -> str:
    """Return the endpoint that will actually be used by the configured provider."""

    config = settings or get_settings()
    if (
        config.web_search_provider == "tavily"
        and config.web_search_endpoint == BRAVE_DEFAULT_ENDPOINT
    ):
        return TavilySearchProvider.default_endpoint
    return config.web_search_endpoint

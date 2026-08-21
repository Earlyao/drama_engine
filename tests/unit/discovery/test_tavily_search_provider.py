"""Tests for Tavily SearchProvider integration."""

from __future__ import annotations

import httpx
import pytest

from drama_engine.cli.main import _build_web_source
from drama_engine.config.settings import get_settings
from drama_engine.discovery import (
    SearchProviderConfigurationError,
    SearchProviderRateLimitError,
    SearchProviderRequestError,
    SearchProviderResponseError,
    SearchProviderTimeoutError,
    TavilySearchProvider,
    WebSearchDiscoverySource,
)


def client_for(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_tavily_successful_search_mapping() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer test-key"
        payload = request.read().decode()
        assert "2026" in payload
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "2026短剧热榜：《星河逆袭》登顶",
                        "url": "https://example.com/ranking/star-rise",
                        "content": "本周短剧热度排行，《星河逆袭》播放量突破800万。",
                        "score": 0.91,
                        "published_date": "2026-08-18T00:00:00Z",
                    }
                ]
            },
        )

    provider = TavilySearchProvider(
        api_key="test-key", http_client=client_for(httpx.MockTransport(handler))
    )

    results = provider.search("2026 热播短剧", 10)

    assert len(results) == 1
    assert results[0].source == "tavily"
    assert results[0].snippet.startswith("本周短剧")
    assert results[0].published_at is not None
    assert results[0].metadata["score"] == 0.91


def test_tavily_empty_result() -> None:
    provider = TavilySearchProvider(
        api_key="test-key",
        http_client=client_for(
            httpx.MockTransport(lambda request: httpx.Response(200, json={"results": []}))
        ),
    )

    assert provider.search("2026 热播短剧", 10) == []


def test_tavily_malformed_result() -> None:
    provider = TavilySearchProvider(
        api_key="test-key",
        http_client=client_for(
            httpx.MockTransport(lambda request: httpx.Response(200, json={"results": {}}))
        ),
    )

    with pytest.raises(SearchProviderResponseError):
        provider.search("2026 热播短剧", 10)


def test_tavily_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timeout", request=request)

    provider = TavilySearchProvider(
        api_key="test-key", max_retries=0, http_client=client_for(httpx.MockTransport(handler))
    )

    with pytest.raises(SearchProviderTimeoutError):
        provider.search("2026 热播短剧", 10)


@pytest.mark.parametrize("status", [401, 403])
def test_tavily_auth_errors(status: int) -> None:
    provider = TavilySearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(status))),
    )

    with pytest.raises(SearchProviderConfigurationError):
        provider.search("2026 热播短剧", 10)


def test_tavily_rate_limit() -> None:
    provider = TavilySearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(429))),
    )

    with pytest.raises(SearchProviderRateLimitError):
        provider.search("2026 热播短剧", 10)


def test_tavily_5xx_error() -> None:
    provider = TavilySearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(503))),
    )

    with pytest.raises(SearchProviderRequestError):
        provider.search("2026 热播短剧", 10)


def test_tavily_missing_api_key() -> None:
    with pytest.raises(SearchProviderConfigurationError):
        TavilySearchProvider(api_key="")


def test_provider_selection_tavily(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "test-key")
    get_settings.cache_clear()

    source = _build_web_source(queries=["2026 热播短剧"], limit=10)

    assert isinstance(source, WebSearchDiscoverySource)
    assert isinstance(source.search_provider, TavilySearchProvider)

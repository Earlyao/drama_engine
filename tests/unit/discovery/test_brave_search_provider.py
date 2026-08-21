"""Tests for the real public web SearchProvider integration layer."""

from __future__ import annotations

import httpx
import pytest

from drama_engine.cli.main import CLIError, _build_web_source
from drama_engine.config.settings import get_settings
from drama_engine.discovery import (
    BraveSearchProvider,
    MockSearchProvider,
    SearchProviderConfigurationError,
    SearchProviderRateLimitError,
    SearchProviderRequestError,
    SearchProviderResponseError,
    SearchProviderTimeoutError,
    WebSearchDiscoverySource,
)


def client_for(handler: httpx.MockTransport) -> httpx.Client:
    """Build an httpx client backed by a mock transport."""

    return httpx.Client(transport=handler)


def test_brave_successful_search_mapping() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Subscription-Token") == "test-key"
        assert request.headers.get("Cache-Control") == "no-cache"
        assert request.headers.get("Accept-Encoding") == "gzip"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {
                            "title": "2026短剧热榜：《星河逆袭》登顶",
                            "url": "https://example.com/ranking/star-rise",
                            "description": "本周短剧热度排行，《星河逆袭》播放量突破800万。",
                            "page_age": "2026-08-18T00:00:00Z",
                            "language": "zh-hans",
                        }
                    ]
                }
            },
        )

    provider = BraveSearchProvider(
        api_key="test-key", http_client=client_for(httpx.MockTransport(handler))
    )

    results = provider.search("2026 热播短剧", 10)

    assert len(results) == 1
    assert results[0].title.startswith("2026短剧热榜")
    assert str(results[0].url) == "https://example.com/ranking/star-rise"
    assert results[0].source == "brave"
    assert results[0].published_at is not None
    assert results[0].metadata["language"] == "zh-hans"


def test_brave_empty_result() -> None:
    provider = BraveSearchProvider(
        api_key="test-key",
        http_client=client_for(
            httpx.MockTransport(lambda request: httpx.Response(200, json={"web": {"results": []}}))
        ),
    )

    assert provider.search("2026 热播短剧", 10) == []


def test_brave_malformed_result() -> None:
    provider = BraveSearchProvider(
        api_key="test-key",
        http_client=client_for(
            httpx.MockTransport(lambda request: httpx.Response(200, json={"web": {"results": {}}}))
        ),
    )

    with pytest.raises(SearchProviderResponseError):
        provider.search("2026 热播短剧", 10)


def test_brave_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timeout", request=request)

    provider = BraveSearchProvider(
        api_key="test-key", max_retries=0, http_client=client_for(httpx.MockTransport(handler))
    )

    with pytest.raises(SearchProviderTimeoutError):
        provider.search("2026 热播短剧", 10)


@pytest.mark.parametrize("status", [401, 403])
def test_brave_auth_errors(status: int) -> None:
    provider = BraveSearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(status))),
    )

    with pytest.raises(SearchProviderConfigurationError):
        provider.search("2026 热播短剧", 10)


def test_brave_rate_limit() -> None:
    provider = BraveSearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(429))),
    )

    with pytest.raises(SearchProviderRateLimitError):
        provider.search("2026 热播短剧", 10)


def test_brave_5xx_error() -> None:
    provider = BraveSearchProvider(
        api_key="test-key",
        http_client=client_for(httpx.MockTransport(lambda request: httpx.Response(503))),
    )

    with pytest.raises(SearchProviderRequestError):
        provider.search("2026 热播短剧", 10)


def test_brave_missing_api_key() -> None:
    with pytest.raises(SearchProviderConfigurationError):
        BraveSearchProvider(api_key="")


def test_provider_selection_brave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "brave")
    monkeypatch.setenv("WEB_SEARCH_API_KEY", "test-key")
    get_settings.cache_clear()

    source = _build_web_source(queries=["2026 热播短剧"], limit=10)

    assert isinstance(source, WebSearchDiscoverySource)
    assert isinstance(source.search_provider, BraveSearchProvider)


def test_provider_selection_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "unknown")
    get_settings.cache_clear()

    with pytest.raises(CLIError, match="Unsupported"):
        _build_web_source(queries=["2026 热播短剧"], limit=10)


def test_mock_provider_still_works() -> None:
    assert MockSearchProvider().search("2026 热播短剧", 1)


def test_web_search_discovery_source_still_works() -> None:
    source = WebSearchDiscoverySource(
        search_provider=MockSearchProvider(), queries=["2026 热播短剧"], limit=10
    )

    assert source.discover()
    assert source.collect_signals()

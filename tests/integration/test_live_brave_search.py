"""Opt-in live integration test for Brave Search provider."""

from __future__ import annotations

import os

import pytest

from drama_engine.discovery import BraveSearchProvider, TavilySearchProvider


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_LIVE_SEARCH_TESTS") != "1", reason="live search tests disabled")
def test_live_brave_search_single_query() -> None:
    api_key = os.getenv("WEB_SEARCH_API_KEY")
    if not api_key:
        pytest.skip("WEB_SEARCH_API_KEY is not set")

    provider = BraveSearchProvider(api_key=api_key)
    results = provider.search("2026 热播短剧", 1)

    assert isinstance(results, list)


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_LIVE_SEARCH_TESTS") != "1", reason="live search tests disabled")
def test_live_tavily_search_single_query() -> None:
    api_key = os.getenv("TAVILY_API_KEY") or os.getenv("WEB_SEARCH_API_KEY")
    if not api_key:
        pytest.skip("TAVILY_API_KEY/WEB_SEARCH_API_KEY is not set")

    provider = TavilySearchProvider(api_key=api_key)
    results = provider.search("2026 热播短剧", 1)

    assert isinstance(results, list)

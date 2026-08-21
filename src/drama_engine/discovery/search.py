"""Public web search provider abstractions for discovery."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

import httpx
from pydantic import SecretStr


@dataclass(frozen=True)
class SearchResult:
    """Provider-independent public search result."""

    title: str
    url: str
    snippet: str
    source: str
    rank: int | None = None
    query: str | None = None
    published_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def with_query(self, query: str) -> SearchResult:
        """Return a copy carrying the originating search query."""

        return SearchResult(
            title=self.title,
            url=self.url,
            snippet=self.snippet,
            source=self.source,
            rank=self.rank,
            query=query,
            published_at=self.published_at,
            metadata=self.metadata,
        )


class SearchProvider(Protocol):
    """Stable interface for public search providers."""

    provider_name: str

    def search(self, query: str, limit: int) -> list[SearchResult]:
        """Search publicly accessible sources."""


class SearchProviderConfigurationError(RuntimeError):
    """Raised when web discovery has no configured provider."""


class SearchProviderRequestError(RuntimeError):
    """Raised for provider request failures."""


class SearchProviderRateLimitError(SearchProviderRequestError):
    """Raised when a search provider rate limit is reached."""


class SearchProviderTimeoutError(SearchProviderRequestError):
    """Raised when a search provider request times out."""


class SearchProviderResponseError(SearchProviderRequestError):
    """Raised when a provider response is malformed."""


class BraveSearchProvider:
    """SearchProvider implementation using Brave Search API."""

    provider_name = "brave"

    def __init__(
        self,
        *,
        api_key: SecretStr | str | None,
        endpoint: str = "https://api.search.brave.com/res/v1/web/search",
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        http_client: httpx.Client | None = None,
    ) -> None:
        if api_key is None:
            raise SearchProviderConfigurationError("WEB_SEARCH_API_KEY is required for Brave")
        key = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        if not key.strip():
            raise SearchProviderConfigurationError("WEB_SEARCH_API_KEY is required for Brave")
        if not endpoint.strip():
            raise SearchProviderConfigurationError("WEB_SEARCH_ENDPOINT must not be empty")
        self._api_key = key
        self._endpoint = endpoint
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._http_client = http_client

    def search(self, query: str, limit: int) -> list[SearchResult]:
        """Search Brave and map results into SearchResult objects."""

        if not query.strip():
            return []
        if limit <= 0:
            return []
        attempts = self._max_retries + 1
        last_error: SearchProviderRequestError | None = None
        for attempt in range(attempts):
            try:
                response = self._request(query=query, limit=limit)
                return [
                    result if result.query is not None else result.with_query(query)
                    for result in self._map_response(response)
                ]
            except SearchProviderRateLimitError:
                raise
            except SearchProviderTimeoutError as exc:
                last_error = exc
                if attempt == attempts - 1:
                    raise
            except SearchProviderRequestError:
                raise
        if last_error is not None:
            raise last_error
        return []

    def _request(self, *, query: str, limit: int) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Cache-Control": "no-cache",
            "X-Subscription-Token": self._api_key,
        }
        params: dict[str, str | int] = {"q": query, "count": min(limit, 20)}
        try:
            if self._http_client is not None:
                response = self._http_client.get(
                    self._endpoint,
                    params=params,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.get(self._endpoint, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            raise SearchProviderTimeoutError("search provider request timed out") from exc
        except httpx.HTTPError as exc:
            raise SearchProviderRequestError("search provider request failed") from exc
        if response.status_code in {401, 403}:
            raise SearchProviderConfigurationError("search provider rejected credentials")
        if response.status_code == 429:
            raise SearchProviderRateLimitError("search provider rate limit reached")
        if response.status_code >= 500:
            raise SearchProviderRequestError("search provider temporary server error")
        if response.status_code >= 400:
            raise SearchProviderRequestError(
                f"search provider HTTP error {response.status_code}: {_safe_error_text(response)}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise SearchProviderResponseError("search provider returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SearchProviderResponseError("search provider response must be an object")
        return data

    def _map_response(self, data: dict[str, Any]) -> list[SearchResult]:
        web = data.get("web", {})
        if not isinstance(web, dict):
            raise SearchProviderResponseError("search provider response field web is malformed")
        raw_results = web.get("results", [])
        if raw_results is None:
            return []
        if not isinstance(raw_results, list):
            raise SearchProviderResponseError("search provider results field is malformed")
        results: list[SearchResult] = []
        for item in raw_results:
            if not isinstance(item, dict):
                raise SearchProviderResponseError("search provider result item is malformed")
            title = str(item.get("title") or "").strip()
            url = str(item.get("url") or "").strip()
            snippet = str(item.get("description") or item.get("snippet") or "").strip()
            if not title or not url:
                continue
            published_at = _parse_provider_datetime(item.get("page_age") or item.get("date"))
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source=self.provider_name,
                    rank=_optional_int(item.get("rank")),
                    published_at=published_at,
                    metadata={
                        "provider": self.provider_name,
                        "subtype": item.get("subtype"),
                        "language": item.get("language"),
                        "family_friendly": item.get("family_friendly"),
                    },
                )
            )
        return results


class TavilySearchProvider:
    """SearchProvider implementation using Tavily Search API."""

    provider_name = "tavily"
    default_endpoint = "https://api.tavily.com/search"

    def __init__(
        self,
        *,
        api_key: SecretStr | str | None,
        endpoint: str = default_endpoint,
        timeout_seconds: float = 10.0,
        max_retries: int = 1,
        http_client: httpx.Client | None = None,
    ) -> None:
        if api_key is None:
            raise SearchProviderConfigurationError("WEB_SEARCH_API_KEY is required for Tavily")
        key = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        if not key.strip():
            raise SearchProviderConfigurationError("WEB_SEARCH_API_KEY is required for Tavily")
        if not endpoint.strip():
            raise SearchProviderConfigurationError("WEB_SEARCH_ENDPOINT must not be empty")
        self._api_key = key
        self._endpoint = endpoint
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._http_client = http_client

    def search(self, query: str, limit: int) -> list[SearchResult]:
        """Search Tavily and map results into SearchResult objects."""

        if not query.strip() or limit <= 0:
            return []
        attempts = self._max_retries + 1
        last_error: SearchProviderRequestError | None = None
        for attempt in range(attempts):
            try:
                response = self._request(query=query, limit=limit)
                return [
                    result if result.query is not None else result.with_query(query)
                    for result in self._map_response(response)
                ]
            except SearchProviderRateLimitError:
                raise
            except SearchProviderTimeoutError as exc:
                last_error = exc
                if attempt == attempts - 1:
                    raise
            except SearchProviderRequestError:
                raise
        if last_error is not None:
            raise last_error
        return []

    def _request(self, *, query: str, limit: int) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        payload: dict[str, object] = {
            "query": query,
            "max_results": min(limit, 20),
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    self._endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(self._endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise SearchProviderTimeoutError("search provider request timed out") from exc
        except httpx.HTTPError as exc:
            raise SearchProviderRequestError("search provider request failed") from exc
        if response.status_code in {401, 403}:
            raise SearchProviderConfigurationError("search provider rejected credentials")
        if response.status_code == 429:
            raise SearchProviderRateLimitError("search provider rate limit reached")
        if response.status_code >= 500:
            raise SearchProviderRequestError("search provider temporary server error")
        if response.status_code >= 400:
            raise SearchProviderRequestError(
                f"search provider HTTP error {response.status_code}: {_safe_error_text(response)}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise SearchProviderResponseError("search provider returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SearchProviderResponseError("search provider response must be an object")
        return data

    def _map_response(self, data: dict[str, Any]) -> list[SearchResult]:
        raw_results = data.get("results", [])
        if raw_results is None:
            return []
        if not isinstance(raw_results, list):
            raise SearchProviderResponseError("search provider results field is malformed")
        results: list[SearchResult] = []
        for item in raw_results:
            if not isinstance(item, dict):
                raise SearchProviderResponseError("search provider result item is malformed")
            title = str(item.get("title") or "").strip()
            url = str(item.get("url") or "").strip()
            snippet = str(item.get("content") or item.get("snippet") or "").strip()
            if not title or not url:
                continue
            published_at = _parse_provider_datetime(
                item.get("published_date") or item.get("published_at") or item.get("date")
            )
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                    source=self.provider_name,
                    rank=_optional_int(item.get("rank")),
                    published_at=published_at,
                    metadata={
                        "provider": self.provider_name,
                        "score": item.get("score"),
                    },
                )
            )
        return results


class MockSearchProvider:
    """Deterministic search provider for tests and local demonstrations."""

    provider_name = "mock"

    def __init__(self, results_by_query: dict[str, list[SearchResult]] | None = None) -> None:
        self._results_by_query = results_by_query or default_mock_results()
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, limit: int) -> list[SearchResult]:
        """Return deterministic mock results for a query."""

        self.calls.append((query, limit))
        return list(self._results_by_query.get(query, []))[:limit]


def default_mock_results() -> dict[str, list[SearchResult]]:
    """Return deterministic mock search results covering extraction edge cases."""

    return {
        "2026 热播短剧": [
            SearchResult(
                title="2026短剧热榜：《星河逆袭》登顶",
                url="https://example.com/ranking/star-rise",
                snippet="本周短剧热度排行，《星河逆袭》播放量突破800万，位列热榜第一。",
                source="mock-search",
                metadata={"rank": 1, "views": 8_000_000, "source_type": "ranking"},
            ),
            SearchResult(
                title="无关新闻：电影市场观察",
                url="https://example.com/movie-news",
                snippet="这是一条电影行业新闻，不包含短剧候选。",
                source="mock-search",
            ),
        ],
        "2026 热门短剧": [
            SearchResult(
                title="热门短剧《星河逆袭》完整版讨论升温",
                url="https://news.example.org/star-rise-discussion",
                snippet="当前热门短剧《星河逆袭》在多个平台热议，本周评论快速增长。",
                source="mock-search",
                metadata={"comments": 12_000, "source_type": "news"},
            ),
            SearchResult(
                title="2026短剧热榜：月光协议登顶",
                url="https://example.com/ranking/moon",
                snippet="本周短剧热度排行，月光协议播放量达到300万。",
                source="mock-search",
                metadata={"rank": 2, "views": 3_000_000, "source_type": "ranking"},
            ),
        ],
        "2026 短剧 热榜": [
            SearchResult(
                title="短剧周榜：《月光协议》进入前三",
                url="https://weekly.example.net/moon",
                snippet="短剧周榜显示，《月光协议》热度排行第三。",
                source="mock-search",
                metadata={"rank": 3, "source_type": "ranking"},
            )
        ],
    }


def _parse_provider_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _safe_error_text(response: httpx.Response) -> str:
    """Return a short provider error body without exposing request headers/secrets."""

    text = response.text.strip().replace("\n", " ")
    if not text:
        return "no response body"
    return text[:300]


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, str)):
        return int(value)
    return None

# Public Web Discovery

## Architecture

```text
SearchProvider -> SearchResult -> DramaCandidateExtractor -> DramaNormalizer
  -> DatabaseDiscoveryService -> HotScoreCalculator -> ResearchQueueService
```

Discovery remains separate from Drama DNA extraction and story generation.

## SearchProvider

`SearchProvider.search(query, limit)` returns provider-independent `SearchResult` objects:

- title
- url
- snippet
- source
- published_at
- metadata

No API keys, cookies, authorization headers, or private user data are stored in these models.

## Provider configuration

`drama discover --source web` requires a configured provider. In this task the only executable provider is deterministic `mock` for tests/local demonstration:

```bash
WEB_SEARCH_PROVIDER=mock drama discover --source web --query "2026 热播短剧" --limit 20
```

If no provider is configured, the CLI prints a clear configuration error. No live search-engine HTML scraping is implemented.

## Candidate extraction

`DramaCandidateExtractor` uses result title, snippet, URL, and metadata to identify probable short-drama titles. It preserves evidence on source signals:

- search query
- result title
- URL
- snippet
- provider/source
- observation timestamp
- raw metadata

## EvidenceScore and confidence

EvidenceScore is deterministic and separate from HotScore. Rules add points for recognized ranking sources, explicit ranking/popularity text, play-count metrics, current-week/current-date language, multiple domains, multiple queries, platform-specific mentions, and recency. Scores are clamped to 0-100.

Confidence mapping:

- HIGH: EvidenceScore >= 80
- MEDIUM: 50 <= EvidenceScore < 80
- LOW: EvidenceScore < 50

## HotScore limitations

The system does not fabricate views, likes, ranking, comments, shares, or growth. If web evidence lacks metrics, records are marked `INSUFFICIENT_DATA`. CLI output displays score status so users can distinguish measured HotScores from insufficient-data candidates.

## Safety limitations

The implementation does not:

- bypass authentication, paywalls, CAPTCHA, robots, or anti-bot systems
- scrape private/authenticated/paid content
- download full episodes or copyrighted video
- impersonate users
- implement RedNote/Douyin scraping

Future live providers should be official APIs, authorized exports, or compliant public data feeds.

## Brave Search provider

TASK-010A.1 adds `BraveSearchProvider`, an implementation of `SearchProvider` backed by the official Brave Search API. Configure it with:

```bash
WEB_SEARCH_PROVIDER=brave
WEB_SEARCH_API_KEY=<your Brave Search API key>
WEB_SEARCH_ENDPOINT=https://api.search.brave.com/res/v1/web/search
WEB_SEARCH_TIMEOUT_SECONDS=10
WEB_SEARCH_MAX_RETRIES=1
```

CLI usage:

```bash
drama discover --source web --query "2026 热播短剧" --limit 10
```

The provider maps Brave web results into `SearchResult` and does not expose provider-specific payloads to the discovery service. It does not fabricate views, likes, comments, rankings, or publication dates. If Brave does not return a field, the mapped result leaves it unavailable.

### Error handling

The provider translates common failures into application-level errors:

- missing API key: configuration error
- HTTP 401/403: credential configuration error
- HTTP 429: rate-limit error
- timeout: timeout error
- HTTP 5xx: transient request error
- malformed JSON/shape: response error

The API key and authorization headers are never printed or logged.

### Rate limits and cost

Brave Search API usage may have rate limits and billing depending on account plan. Keep `WEB_SEARCH_MAX_RETRIES` conservative and avoid broad query fan-out until a budget and quota policy exists.

### Adding another provider

Implement `SearchProvider.search(query, limit)`, map provider results to `SearchResult`, keep credentials in Settings/environment variables, and add provider selection in the CLI without changing `DiscoveryService`.

## Tavily provider

Tavily is also supported as a real SearchProvider. Configure it with either `WEB_SEARCH_API_KEY` or `TAVILY_API_KEY`:

```bash
WEB_SEARCH_PROVIDER=tavily
TAVILY_API_KEY=<your Tavily API key>
# optional override; default is https://api.tavily.com/search
WEB_SEARCH_ENDPOINT=https://api.tavily.com/search
```

CLI usage is the same:

```bash
drama discover --source web --query "2026 热播短剧" --limit 10
```

The Tavily provider maps `results[].title`, `results[].url`, and `results[].content` into the provider-independent `SearchResult`. It does not fabricate play counts, rankings, publication dates, likes, comments, or shares.

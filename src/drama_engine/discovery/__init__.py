"""Hot drama discovery package exports."""

from drama_engine.discovery.normalizer import DramaNormalizer
from drama_engine.discovery.provider_factory import (
    SUPPORTED_SEARCH_PROVIDERS,
    create_search_provider,
    effective_search_endpoint,
)
from drama_engine.discovery.scoring import HotScoreCalculator
from drama_engine.discovery.search import (
    BraveSearchProvider,
    MockSearchProvider,
    SearchProvider,
    SearchProviderConfigurationError,
    SearchProviderRateLimitError,
    SearchProviderRequestError,
    SearchProviderResponseError,
    SearchProviderTimeoutError,
    SearchResult,
    TavilySearchProvider,
)
from drama_engine.discovery.sources import (
    DiscoveryRunSummary,
    DiscoverySource,
    DouyinDiscoverySource,
    ManualDiscoverySource,
    RedNoteDiscoverySource,
    WebSearchDiscoverySource,
    run_discovery_source,
)
from drama_engine.discovery.web_extractor import (
    DramaCandidateExtractor,
    ExtractedDramaEvidence,
    confidence_for_evidence_score,
)

__all__ = [
    "BraveSearchProvider",
    "DiscoveryRunSummary",
    "DramaCandidateExtractor",
    "DiscoverySource",
    "DouyinDiscoverySource",
    "DramaNormalizer",
    "ExtractedDramaEvidence",
    "HotScoreCalculator",
    "ManualDiscoverySource",
    "MockSearchProvider",
    "RedNoteDiscoverySource",
    "SearchProvider",
    "SearchProviderConfigurationError",
    "SearchProviderRateLimitError",
    "SearchProviderRequestError",
    "SearchProviderResponseError",
    "SearchProviderTimeoutError",
    "SearchResult",
    "SUPPORTED_SEARCH_PROVIDERS",
    "TavilySearchProvider",
    "create_search_provider",
    "effective_search_endpoint",
    "WebSearchDiscoverySource",
    "confidence_for_evidence_score",
    "run_discovery_source",
]

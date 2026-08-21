"""Discovery source adapters."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

from drama_engine.discovery.normalizer import DramaNormalizer
from drama_engine.discovery.search import SearchProvider
from drama_engine.discovery.web_extractor import (
    DramaCandidateExtractor,
    ExtractedDramaEvidence,
    SearchResultObservation,
)
from drama_engine.schemas.discovery import (
    DiscoverySourceType,
    DramaCandidate,
    DramaSourceSignal,
    MeasurementType,
)


@dataclass(frozen=True)
class DiscoveryRunSummary:
    """Observability summary for one discovery run."""

    run_id: UUID
    source: str
    started_at: datetime
    completed_at: datetime
    candidate_count: int
    error_count: int


class DiscoverySource(Protocol):
    """Stable interface for public drama discovery sources."""

    @property
    def source_name(self) -> str:
        """Human-readable source name."""
        ...

    @property
    def source_type(self) -> DiscoverySourceType:
        """Source type."""
        ...

    @property
    def public_url(self) -> str:
        """Public source URL."""
        ...

    def discover(self) -> list[DramaCandidate]:
        """Discover publicly visible candidate dramas."""
        ...

    def collect_signals(self) -> list[DramaSourceSignal]:
        """Collect source evidence for scoring."""
        ...


@dataclass
class ManualDiscoverySource:
    """Discovery source backed by provided local fixture data."""

    records: Iterable[dict[str, Any]]
    normalizer: DramaNormalizer = field(default_factory=DramaNormalizer)
    source_name: str = "manual"
    source_type: DiscoverySourceType = DiscoverySourceType.MANUAL
    public_url: str = "manual://local"

    @classmethod
    def from_json_file(cls, path: Path) -> ManualDiscoverySource:
        """Load manual discovery records from a JSON fixture file."""

        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, list):
            raise ValueError("manual discovery fixture must contain a JSON list")
        return cls(records=records)

    def discover(self) -> list[DramaCandidate]:
        """Return normalized candidates from local records."""

        candidates: list[DramaCandidate] = []
        for record in self.records:
            title = str(record["title"])
            source = str(record.get("source") or self.source_name)
            source_url = str(record["source_url"])
            discovered_at = _parse_datetime(record.get("discovered_at"))
            candidates.append(
                DramaCandidate(
                    title=title,
                    normalized_title=self.normalizer.normalize_title(title),
                    genre=record.get("genre"),
                    source=source,
                    source_url=source_url,
                    discovered_at=discovered_at,
                )
            )
        return candidates

    def collect_signals(self) -> list[DramaSourceSignal]:
        """Return source evidence from local records."""

        signals: list[DramaSourceSignal] = []
        for record in self.records:
            signals.append(
                DramaSourceSignal(
                    drama_title=str(record["title"]),
                    source=str(record.get("source") or self.source_name),
                    source_url=str(record["source_url"]),
                    rank=record.get("rank"),
                    views=record.get("views"),
                    likes=record.get("likes"),
                    comments=record.get("comments"),
                    shares=record.get("shares"),
                    published_at=_parse_optional_datetime(record.get("published_at")),
                    observed_at=_parse_datetime(record.get("observed_at")),
                    raw_metadata=dict(record.get("raw_metadata") or {}),
                    extraction_method="manual_record",
                    extraction_weight=100.0,
                    measurement_type=MeasurementType.DIRECT_MEASURED
                    if any(
                        record.get(key) is not None
                        for key in ("rank", "views", "likes", "comments", "shares")
                    )
                    else MeasurementType.INSUFFICIENT_DATA,
                    popularity_value=record.get("views") or record.get("rank"),
                    popularity_attribution="ACCEPTED"
                    if any(
                        record.get(key) is not None
                        for key in ("rank", "views", "likes", "comments", "shares")
                    )
                    else None,
                    popularity_reason="manual fixture candidate-specific metric"
                    if any(
                        record.get(key) is not None
                        for key in ("rank", "views", "likes", "comments", "shares")
                    )
                    else "manual fixture without popularity metric",
                )
            )
        return signals


@dataclass
class WebSearchDiscoverySource:
    """Public web/search based discovery using an injected compliant SearchProvider."""

    search_provider: SearchProvider
    queries: list[str]
    limit: int = 20
    extractor: DramaCandidateExtractor = field(default_factory=DramaCandidateExtractor)
    source_name: str = "web"
    source_type: DiscoverySourceType = DiscoverySourceType.WEB
    public_url: str = "public-search-provider"
    _extracted: list[ExtractedDramaEvidence] | None = field(default=None, init=False)
    rejected_count: int = field(default=0, init=False)
    raw_result_count: int = field(default=0, init=False)
    observations: list[SearchResultObservation] = field(default_factory=list, init=False)

    def discover(self) -> list[DramaCandidate]:
        """Search public sources and return extracted candidates."""

        return [item.candidate for item in self._get_extracted()]

    def collect_signals(self) -> list[DramaSourceSignal]:
        """Return source evidence extracted from public search results."""

        return [item.signal for item in self._get_extracted()]

    def _get_extracted(self) -> list[ExtractedDramaEvidence]:
        if self._extracted is None:
            results_by_query = {
                query: self.search_provider.search(query, self.limit) for query in self.queries
            }
            self.raw_result_count = sum(len(results) for results in results_by_query.values())
            self._extracted = self.extractor.extract(results_by_query=results_by_query)
            self.rejected_count = self.extractor.rejected_count
            self.observations = list(self.extractor.observations)
        return self._extracted


@dataclass(frozen=True)
class RedNoteDiscoverySource:
    """Placeholder for a future RedNote adapter.

    Required future data: public trend/search results, rank, engagement counts, and public URLs.
    Required access: an approved public API or authorized export. Private/authenticated/paid data
    must not be scraped or bypassed.
    """

    source_name: str = "rednote"
    source_type: DiscoverySourceType = DiscoverySourceType.REDNOTE
    public_url: str = "https://www.xiaohongshu.com/"

    def discover(self) -> list[DramaCandidate]:
        return []

    def collect_signals(self) -> list[DramaSourceSignal]:
        return []


@dataclass(frozen=True)
class DouyinDiscoverySource:
    """Placeholder for a future Douyin adapter.

    Required future data: authorized public ranking/search metadata and engagement counts.
    Required access: official API, approved export, or documented public data feed. Do not automate
    brittle browsers or bypass anti-bot/access controls.
    """

    source_name: str = "douyin"
    source_type: DiscoverySourceType = DiscoverySourceType.DOUYIN
    public_url: str = "https://www.douyin.com/"

    def discover(self) -> list[DramaCandidate]:
        return []

    def collect_signals(self) -> list[DramaSourceSignal]:
        return []


def run_discovery_source(
    source: DiscoverySource,
) -> tuple[list[DramaCandidate], DiscoveryRunSummary]:
    """Run a discovery source and return candidates plus observability summary."""

    started_at = datetime.now(timezone.utc)
    error_count = 0
    try:
        candidates = source.discover()
    except Exception:
        candidates = []
        error_count = 1
    completed_at = datetime.now(timezone.utc)
    return candidates, DiscoveryRunSummary(
        run_id=uuid4(),
        source=source.source_name,
        started_at=started_at,
        completed_at=completed_at,
        candidate_count=len(candidates),
        error_count=error_count,
    )


def _parse_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def _parse_optional_datetime(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    return _parse_datetime(value)

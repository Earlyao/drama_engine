"""Discovery research-queue evidence audit helpers."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlparse
from uuid import UUID

from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    DramaSourceSignalRecord,
)

_STRONG_METHODS = {"table_row", "headline_direct", "structured_metadata"}
_DIRECT_MEASURED = "DIRECT_MEASURED"
_ACCEPTED = "ACCEPTED"


@dataclass(frozen=True)
class QueuedCandidateEvidenceBundle:
    """Persisted candidate evidence required for queue auditing."""

    candidate: DramaCandidateRecord
    queue_item: DramaResearchQueueItemRecord
    latest_score: DramaHotScoreRecord | None
    signals: list[DramaSourceSignalRecord]


@dataclass(frozen=True)
class CandidateAuditResult:
    """Deterministic audit result for one queued candidate."""

    candidate_id: UUID
    title: str
    hot_score: float | None
    priority: str
    queue_status: str
    measurement_type: str
    extraction_method: str | None
    extraction_weight: float | None
    popularity_value: int | None
    popularity_attribution: str | None
    popularity_reason: str | None
    rank: int | None
    ranking_attribution: str
    ranking_reason: str
    source_count: int
    independent_domains: list[str]
    evidence_quality: str
    queue_eligible: bool
    eligibility_reason: str
    evidence: list[dict[str, object]]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation."""

        return {
            "candidate_id": str(self.candidate_id),
            "title": self.title,
            "hot_score": self.hot_score,
            "priority": self.priority,
            "queue_status": self.queue_status,
            "measurement": {
                "type": self.measurement_type,
                "extraction_method": self.extraction_method,
                "extraction_weight": self.extraction_weight,
            },
            "popularity": {
                "value": self.popularity_value,
                "attribution": self.popularity_attribution,
                "reason": self.popularity_reason,
            },
            "ranking": {
                "rank": self.rank,
                "attribution": self.ranking_attribution,
                "reason": self.ranking_reason,
            },
            "sources": {
                "source_count": self.source_count,
                "independent_domains": self.independent_domains,
            },
            "evidence_quality": self.evidence_quality,
            "queue_eligibility": {
                "status": "PASS" if self.queue_eligible else "FAIL",
                "reason": self.eligibility_reason,
            },
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class QueueAuditResult:
    """Full queue audit summary plus candidate details."""

    candidates: list[CandidateAuditResult]
    measurement_type_counts: Counter[str]
    extraction_method_counts: Counter[str]
    popularity_attribution_counts: Counter[str]
    ranking_attribution_counts: Counter[str]
    evidence_quality_counts: Counter[str]
    independent_source_count_buckets: Counter[str]
    fake_rank_leakage: list[CandidateAuditResult]
    page_level_popularity_leakage: list[CandidateAuditResult]
    mention_only_candidates: list[CandidateAuditResult]
    historical_2802_cases: list[CandidateAuditResult]

    @property
    def valid_count(self) -> int:
        """Return queue-eligible candidate count."""

        return sum(1 for candidate in self.candidates if candidate.queue_eligible)

    @property
    def invalid_count(self) -> int:
        """Return non-eligible queued candidate count."""

        return len(self.candidates) - self.valid_count

    @property
    def queue_precision(self) -> float:
        """Return queue precision percentage."""

        if not self.candidates:
            return 100.0
        return round(self.valid_count / len(self.candidates) * 100, 2)

    def to_dict(self) -> dict[str, object]:
        """Return JSON-serializable audit result."""

        return {
            "queue_candidates": len(self.candidates),
            "measurement_type": dict(self.measurement_type_counts),
            "extraction_method": dict(self.extraction_method_counts),
            "candidate_specific_popularity": dict(self.popularity_attribution_counts),
            "candidate_specific_ranking": dict(self.ranking_attribution_counts),
            "evidence_quality": dict(self.evidence_quality_counts),
            "independent_source_count": dict(self.independent_source_count_buckets),
            "valid_candidate_specific_evidence": self.valid_count,
            "invalid_or_mention_only": self.invalid_count,
            "queue_precision": self.queue_precision,
            "fake_rank_leakage": [candidate.to_dict() for candidate in self.fake_rank_leakage],
            "page_level_popularity_leakage": [
                candidate.to_dict() for candidate in self.page_level_popularity_leakage
            ],
            "mention_only_candidates": [
                candidate.to_dict() for candidate in self.mention_only_candidates
            ],
            "historical_2802_cases": [
                candidate.to_dict() for candidate in self.historical_2802_cases
            ],
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }


def audit_queue_candidates(bundles: list[QueuedCandidateEvidenceBundle]) -> QueueAuditResult:
    """Audit queued candidates for candidate-specific evidence quality."""

    candidates = [audit_candidate(bundle) for bundle in bundles]
    measurement_counts: Counter[str] = Counter(
        candidate.measurement_type for candidate in candidates
    )
    method_counts: Counter[str] = Counter(
        candidate.extraction_method or "UNKNOWN" for candidate in candidates
    )
    popularity_counts: Counter[str] = Counter(
        candidate.popularity_attribution or "REJECTED" for candidate in candidates
    )
    ranking_counts: Counter[str] = Counter(
        candidate.ranking_attribution for candidate in candidates
    )
    quality_counts: Counter[str] = Counter(candidate.evidence_quality for candidate in candidates)
    source_buckets: Counter[str] = Counter(
        _source_count_bucket(candidate.independent_domains) for candidate in candidates
    )
    fake_rank = [
        candidate
        for candidate in candidates
        if candidate.rank == 1
        and candidate.extraction_method == "pattern"
        and candidate.measurement_type == _DIRECT_MEASURED
    ]
    page_level = [
        candidate
        for candidate in candidates
        if candidate.popularity_attribution == "REJECTED" and candidate.popularity_value is not None
    ]
    mention_only = [candidate for candidate in candidates if not candidate.queue_eligible]
    historical = [
        candidate
        for candidate in candidates
        if candidate.extraction_method == "pattern"
        and candidate.measurement_type == _DIRECT_MEASURED
        and candidate.rank == 1
        and candidate.hot_score is not None
        and 27.5 <= candidate.hot_score <= 28.5
    ]
    return QueueAuditResult(
        candidates=candidates,
        measurement_type_counts=measurement_counts,
        extraction_method_counts=method_counts,
        popularity_attribution_counts=popularity_counts,
        ranking_attribution_counts=ranking_counts,
        evidence_quality_counts=quality_counts,
        independent_source_count_buckets=source_buckets,
        fake_rank_leakage=fake_rank,
        page_level_popularity_leakage=page_level,
        mention_only_candidates=mention_only,
        historical_2802_cases=historical,
    )


def audit_candidate(bundle: QueuedCandidateEvidenceBundle) -> CandidateAuditResult:
    """Audit one queued candidate."""

    best_signal = _best_signal(bundle.signals)
    domains = sorted({_domain(signal.source_url) for signal in bundle.signals if signal.source_url})
    queue_eligible, reason = _queue_eligibility(bundle.signals)
    ranking_attribution = _ranking_attribution(best_signal)
    evidence_quality = _evidence_quality(bundle.signals)
    evidence = [_signal_evidence_dict(signal) for signal in bundle.signals]
    return CandidateAuditResult(
        candidate_id=bundle.candidate.id,
        title=bundle.candidate.normalized_title,
        hot_score=_decimal_to_float(bundle.latest_score.hot_score if bundle.latest_score else None),
        priority=bundle.queue_item.priority,
        queue_status=bundle.queue_item.status,
        measurement_type=best_signal.measurement_type if best_signal is not None else "UNKNOWN",
        extraction_method=best_signal.extraction_method if best_signal is not None else None,
        extraction_weight=_decimal_to_float(best_signal.extraction_weight if best_signal else None),
        popularity_value=best_signal.popularity_value if best_signal is not None else None,
        popularity_attribution=(
            best_signal.popularity_attribution if best_signal is not None else None
        ),
        popularity_reason=best_signal.popularity_reason if best_signal is not None else None,
        rank=best_signal.rank if best_signal is not None else None,
        ranking_attribution=ranking_attribution,
        ranking_reason=_ranking_reason(best_signal, ranking_attribution),
        source_count=len({signal.source_url for signal in bundle.signals}),
        independent_domains=domains,
        evidence_quality=evidence_quality,
        queue_eligible=queue_eligible,
        eligibility_reason=reason,
        evidence=evidence,
    )


def is_queue_eligible_signal(signal: DramaSourceSignalRecord) -> bool:
    """Return whether a signal satisfies the research queue evidence contract."""

    return (
        signal.measurement_type == _DIRECT_MEASURED
        and (signal.extraction_method in _STRONG_METHODS)
        and signal.popularity_attribution == _ACCEPTED
        and _has_candidate_metric(signal)
    )


def _queue_eligibility(signals: list[DramaSourceSignalRecord]) -> tuple[bool, str]:
    for signal in signals:
        if is_queue_eligible_signal(signal):
            return True, f"candidate-specific {signal.extraction_method} signal"
    if not signals:
        return False, "no source signals"
    methods = sorted({signal.extraction_method or "UNKNOWN" for signal in signals})
    types = sorted({signal.measurement_type for signal in signals})
    return (
        False,
        f"no reliable candidate-specific signal; methods={methods}; measurement_types={types}",
    )


def _best_signal(signals: list[DramaSourceSignalRecord]) -> DramaSourceSignalRecord | None:
    if not signals:
        return None
    return max(signals, key=_signal_sort_key)


def _signal_sort_key(signal: DramaSourceSignalRecord) -> tuple[int, float, int, int]:
    eligible = 1 if is_queue_eligible_signal(signal) else 0
    weight = float(signal.extraction_weight or 0)
    direct = 1 if signal.measurement_type == _DIRECT_MEASURED else 0
    accepted = 1 if signal.popularity_attribution == _ACCEPTED else 0
    return (eligible, weight, direct, accepted)


def _has_candidate_metric(signal: DramaSourceSignalRecord) -> bool:
    return any(
        value is not None
        for value in (signal.rank, signal.views, signal.likes, signal.comments, signal.shares)
    )


def _ranking_attribution(signal: DramaSourceSignalRecord | None) -> str:
    if signal is None or signal.rank is None:
        return "REJECTED"
    if is_queue_eligible_signal(signal):
        return "ACCEPTED"
    return "REJECTED"


def _ranking_reason(signal: DramaSourceSignalRecord | None, attribution: str) -> str:
    if signal is None or signal.rank is None:
        return "no candidate-specific rank"
    if attribution == _ACCEPTED:
        return f"candidate-specific rank via {signal.extraction_method}"
    return f"rank is not queue-eligible via {signal.extraction_method}"


def _evidence_quality(signals: list[DramaSourceSignalRecord]) -> str:
    if any(is_queue_eligible_signal(signal) for signal in signals):
        return "STRONG"
    if any(signal.measurement_type == "CONTEXT_MEASURED" for signal in signals):
        return "MEDIUM"
    return "WEAK"


def _signal_evidence_dict(signal: DramaSourceSignalRecord) -> dict[str, object]:
    metadata = signal.raw_metadata if isinstance(signal.raw_metadata, dict) else {}
    return {
        "source": signal.source,
        "url": signal.source_url,
        "source_title": metadata.get("result_title"),
        "extraction_method": signal.extraction_method,
        "measurement_type": signal.measurement_type,
        "popularity": signal.popularity_value,
        "rank": signal.rank,
        "views": signal.views,
        "popularity_attribution": signal.popularity_attribution,
    }


def _source_count_bucket(domains: list[str]) -> str:
    count = len(domains)
    if count <= 1:
        return "1 source"
    if count == 2:
        return "2 sources"
    return "3+ sources"


def _domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    return host or url


def _decimal_to_float(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)

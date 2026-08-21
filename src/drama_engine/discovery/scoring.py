"""Deterministic hot score calculation with popularity attribution semantics."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from math import log10
from uuid import UUID

from drama_engine.config.settings import Settings, get_settings
from drama_engine.schemas.discovery import (
    DramaHotScore,
    DramaSourceSignal,
    EvidenceConfidence,
    MeasurementType,
    QueuePriority,
    ScoreStatus,
)

ALGORITHM_VERSION = "hot-score-v2"


class HotScoreCalculator:
    """Calculate deterministic 0-100 hot scores from candidate-attributed evidence."""

    def calculate(
        self,
        *,
        drama_id: UUID,
        signals: list[DramaSourceSignal],
        now: datetime | None = None,
    ) -> DramaHotScore:
        """Calculate a score from source evidence."""

        if not signals:
            raise ValueError("at least one source signal is required")
        observed_now = now or datetime.now(timezone.utc)
        measurement_type = self._measurement_type(signals)
        extraction_weight = self._max_extraction_weight(signals)
        evidence_score = self._evidence_score(signals, extraction_weight)
        confidence = self._confidence(evidence_score) if evidence_score is not None else None

        absolute = self._absolute_popularity(signals, measurement_type)
        ranking = self._ranking(signals, measurement_type)
        discussion = self._discussion(signals, measurement_type)
        growth = self._growth(signals, measurement_type)
        freshness = self._freshness(signals, observed_now)
        cross_platform = self._cross_platform(signals)
        evidence_quality = evidence_score or 0.0

        if measurement_type is MeasurementType.INSUFFICIENT_DATA:
            absolute = growth = ranking = freshness = cross_platform = discussion = 0.0
            evidence_quality = 0.0

        hot_score = round(
            0.45 * absolute
            + 0.25 * ranking
            + 0.10 * discussion
            + 0.10 * freshness
            + 0.05 * cross_platform
            + 0.05 * evidence_quality,
            2,
        )
        return DramaHotScore(
            drama_id=drama_id,
            absolute_popularity_score=absolute,
            growth_score=growth,
            ranking_score=ranking,
            freshness_score=freshness,
            cross_platform_score=cross_platform,
            discussion_score=discussion,
            hot_score=hot_score,
            algorithm_version=ALGORITHM_VERSION,
            calculated_at=observed_now,
            evidence_score=evidence_score,
            confidence=confidence,
            score_status=ScoreStatus(measurement_type.value),
            extraction_weight=extraction_weight,
        )

    @staticmethod
    def priority_for_score(hot_score: float, settings: Settings | None = None) -> QueuePriority:
        """Return queue priority using configured thresholds."""

        config = settings or get_settings()
        if hot_score >= config.hot_score_p0_threshold:
            return QueuePriority.P0
        if hot_score >= config.hot_score_p1_threshold:
            return QueuePriority.P1
        if hot_score >= config.hot_score_p2_threshold:
            return QueuePriority.P2
        return QueuePriority.P3

    @staticmethod
    def _measurement_type(signals: list[DramaSourceSignal]) -> MeasurementType:
        types = [signal.measurement_type for signal in signals]
        if any(t is MeasurementType.DIRECT_MEASURED for t in types):
            return MeasurementType.DIRECT_MEASURED
        if any(t is MeasurementType.CONTEXT_MEASURED for t in types):
            return MeasurementType.CONTEXT_MEASURED
        if any(t is MeasurementType.ESTIMATED for t in types):
            return MeasurementType.ESTIMATED
        return MeasurementType.INSUFFICIENT_DATA

    @staticmethod
    def _direct_signals(signals: list[DramaSourceSignal]) -> list[DramaSourceSignal]:
        return [
            signal
            for signal in signals
            if signal.measurement_type is MeasurementType.DIRECT_MEASURED
        ]

    @classmethod
    def _absolute_popularity(
        cls, signals: list[DramaSourceSignal], measurement_type: MeasurementType
    ) -> float:
        if measurement_type is not MeasurementType.DIRECT_MEASURED:
            return 0.0
        views = sum(signal.views or 0 for signal in cls._direct_signals(signals))
        return round(min(100.0, log10(views + 1) / 7 * 100), 2)

    @classmethod
    def _growth(cls, signals: list[DramaSourceSignal], measurement_type: MeasurementType) -> float:
        if measurement_type is not MeasurementType.DIRECT_MEASURED:
            return 0.0
        direct = sorted(cls._direct_signals(signals), key=lambda signal: signal.observed_at)
        if len(direct) < 2:
            return 0.0
        first = direct[0].views or 0
        last = direct[-1].views or 0
        if first <= 0:
            return 0.0
        return round(max(0.0, min(100.0, ((last - first) / first) * 100)), 2)

    @classmethod
    def _ranking(cls, signals: list[DramaSourceSignal], measurement_type: MeasurementType) -> float:
        if measurement_type is not MeasurementType.DIRECT_MEASURED:
            return 0.0
        ranks = [signal.rank for signal in cls._direct_signals(signals) if signal.rank is not None]
        if not ranks:
            return 0.0
        best_rank = min(ranks)
        return round(max(0.0, min(100.0, 101 - best_rank)), 2)

    @staticmethod
    def _freshness(signals: list[DramaSourceSignal], now: datetime) -> float:
        dates = [signal.published_at for signal in signals if signal.published_at is not None]
        if not dates:
            return 0.0
        newest = max(_ensure_aware(date) for date in dates)
        aware_now = _ensure_aware(now)
        age_days = max(0.0, (aware_now - newest).total_seconds() / 86_400)
        return round(max(0.0, min(100.0, 100 - age_days * 5)), 2)

    @staticmethod
    def _cross_platform(signals: list[DramaSourceSignal]) -> float:
        platform_count = len(Counter(signal.source for signal in signals))
        return round(min(100.0, platform_count / 3 * 100), 2)

    @classmethod
    def _discussion(
        cls, signals: list[DramaSourceSignal], measurement_type: MeasurementType
    ) -> float:
        if measurement_type is not MeasurementType.DIRECT_MEASURED:
            return 0.0
        engagement = sum(
            (signal.comments or 0) + (signal.shares or 0) + (signal.likes or 0)
            for signal in cls._direct_signals(signals)
        )
        return round(min(100.0, log10(engagement + 1) / 5 * 100), 2)

    @staticmethod
    def _evidence_score(
        signals: list[DramaSourceSignal], extraction_weight: float | None
    ) -> float | None:
        scores = [signal.evidence_score for signal in signals if signal.evidence_score is not None]
        if not scores:
            return None
        weight = extraction_weight or 20.0
        return round(max(scores) * weight / 100, 2)

    @staticmethod
    def _max_extraction_weight(signals: list[DramaSourceSignal]) -> float | None:
        weights = [
            signal.extraction_weight for signal in signals if signal.extraction_weight is not None
        ]
        if not weights:
            return None
        return max(weights)

    @staticmethod
    def _confidence(evidence_score: float) -> EvidenceConfidence:
        if evidence_score >= 80:
            return EvidenceConfidence.HIGH
        if evidence_score >= 50:
            return EvidenceConfidence.MEDIUM
        return EvidenceConfidence.LOW


def _ensure_aware(value: datetime) -> datetime:
    """Ensure timestamps are timezone-aware UTC for deterministic scoring."""

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value

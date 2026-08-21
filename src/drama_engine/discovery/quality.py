"""Deterministic candidate-title quality scoring."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from drama_engine.discovery.normalizer import DramaNormalizer

_EDITORIAL_MARKERS = (
    "推荐",
    "盘点",
    "排行榜",
    "剧情介绍",
    "演员表",
    "大结局",
    "免费观看",
    "完整版",
    "精彩片段",
    "免费在线观看",
    "合集",
    "解说",
)
_STRUCTURE_MARKERS = ("《", "》", "「", "」", "『", "』")
_RECOGNIZED_DOMAINS = ("duanju", "ranking", "top", "iqiyi", "hongguo", "cnr.cn")


@dataclass(frozen=True)
class CandidateQualityResult:
    """Quality score and reasons for a possible drama title."""

    score: float
    reasons: list[str]


class CandidateQualityScorer:
    """Score whether a record plausibly represents a real drama title."""

    def __init__(self, normalizer: DramaNormalizer | None = None) -> None:
        self._normalizer = normalizer or DramaNormalizer()

    def score(
        self, *, raw_title: str, candidate_title: str, source_url: str
    ) -> CandidateQualityResult:
        """Return deterministic candidate quality from 0 to 100."""

        reasons: list[str] = []
        try:
            canonical_title = self._normalizer.normalize_title(candidate_title)
        except ValueError:
            return CandidateQualityResult(score=0.0, reasons=["empty_or_invalid_title"])

        score = 55.0
        length = len(canonical_title)
        if 3 <= length <= 18:
            score += 20
            reasons.append("good_length")
        elif 19 <= length <= 32:
            score += 8
            reasons.append("long_but_plausible")
        else:
            score -= 25
            reasons.append("poor_length")

        if any(marker in raw_title for marker in _STRUCTURE_MARKERS):
            score += 15
            reasons.append("quoted_or_bracketed")

        if any(marker in raw_title for marker in _EDITORIAL_MARKERS):
            score -= 12
            reasons.append("editorial_source_title")

        punctuation_count = len(re.findall(r"[，,。！？!？:：；;|#]", canonical_title))
        if punctuation_count >= 3:
            score -= 25
            reasons.append("punctuation_heavy")
        elif punctuation_count == 0:
            score += 5
            reasons.append("clean_title")

        clause_count = len(
            [part for part in re.split(r"[，,。！？!？；;]", canonical_title) if part]
        )
        if clause_count >= 3:
            score -= 25
            reasons.append("too_many_clauses")

        sentence_like = re.search(r"(的|了|把|将).{4,}(给|让|使|被)", canonical_title) or any(
            token in canonical_title for token in ("本来", "节奏", "规训", "粉碎")
        )
        if sentence_like:
            score -= 35
            reasons.append("sentence_like")

        domain = urlparse(source_url).netloc.lower()
        if any(token in domain for token in _RECOGNIZED_DOMAINS):
            score += 8
            reasons.append("recognized_domain")

        if re.search(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", canonical_title):
            score -= 20
            reasons.append("contains_date")

        return CandidateQualityResult(score=round(max(0.0, min(100.0, score)), 2), reasons=reasons)

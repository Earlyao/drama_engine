"""Candidate research task lifecycle, evidence extraction, and scoring."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from math import log10
from urllib.parse import urlparse
from uuid import UUID

from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaResearchQueueItemRecord,
    ResearchEvidenceRecord,
    ResearchProfileRecord,
    ResearchTaskRecord,
)
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.discovery.search import SearchProvider, SearchResult
from drama_engine.schemas.research import (
    ConflictResolution,
    ResearchConfidence,
    ResearchEvidence,
    ResearchEvidenceType,
    ResearchProfile,
    ResearchScore,
    ResearchSourceType,
    ResearchStatus,
    ResearchTaskPriority,
    ResearchTaskStatus,
)

_FIELD_PATTERNS: dict[str, re.Pattern[str]] = {
    "episode_count": re.compile(r"(\d{1,4})\s*(?:集|话)"),
    "genre": re.compile(r"(?:类型|题材)[:：]\s*([\u4e00-\u9fffA-Za-z0-9]{2,12})"),
    "release_date": re.compile(
        r"(?:上线|开播|播出|上映|发行)(?:时间|日期)?[:：]?\s*"
        r"(20\d{2}[-年./]\d{1,2}[-月./]\d{1,2}日?)"
    ),
    "ranking": re.compile(r"(?:排名|排行|榜单|第)\s*([0-9]{1,4})"),
}
_VIEW_PATTERN = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万|千|million|billion|m|b)?\s*(?:播放|观看|浏览|views|次播放)",
    re.IGNORECASE,
)
_VIEW_LABEL_FIRST_PATTERN = re.compile(
    r"(?:播放量|观看量|浏览量|views)\s*[:=：]?\s*([0-9]+(?:\.[0-9]+)?)\s*"
    r"(亿|万|千|million|billion|m|b)?",
    re.IGNORECASE,
)
_METRIC_WINDOW = 50
_STRONG_SOURCE_TYPES = {
    ResearchSourceType.OFFICIAL_PLATFORM,
    ResearchSourceType.NEWS,
    ResearchSourceType.RANKING,
}
_KNOWN_PLATFORMS = (
    "红果",
    "爱奇艺",
    "腾讯视频",
    "优酷",
    "芒果TV",
    "抖音",
    "快手",
    "B站",
    "哔哩哔哩",
)
_KNOWN_GENRES = (
    "爱情",
    "都市",
    "逆袭",
    "甜宠",
    "虐恋",
    "古装",
    "玄幻",
    "悬疑",
    "家庭",
    "喜剧",
    "言情",
    "复仇",
    "穿越",
)
_EXTRACTION_METHOD_PRIORITY = {
    "candidate_specific_metric_window": 100,
    "structured_metadata": 90,
    "table_row": 85,
    "title_direct_match": 75,
    "candidate_seed": 50,
    "candidate_context_pattern": 65,
    "known_platform_mention": 60,
    "snippet_mention": 45,
    "page_level_metric_rejected": 10,
}
_SCORE_FIELDS = ("views", "likes", "comments", "shares", "ranking")


@dataclass(frozen=True)
class ResearchRunResult:
    """Result from executing a research task."""

    task: ResearchTaskRecord
    profile: ResearchProfileRecord
    evidence: list[ResearchEvidenceRecord]


class SourceAuthority:
    """Deterministic authority scoring for research sources."""

    weights: dict[ResearchSourceType, int] = {
        ResearchSourceType.OFFICIAL_PLATFORM: 100,
        ResearchSourceType.NEWS: 85,
        ResearchSourceType.RANKING: 80,
        ResearchSourceType.VIDEO: 65,
        ResearchSourceType.SOCIAL: 55,
        ResearchSourceType.ARTICLE: 50,
        ResearchSourceType.SEARCH_RESULT: 35,
        ResearchSourceType.OTHER: 25,
    }

    @classmethod
    def weight(cls, source_type: ResearchSourceType) -> int:
        """Return numeric source authority weight."""

        return cls.weights[source_type]

    @classmethod
    def infer_source_type(cls, result: SearchResult) -> ResearchSourceType:
        """Infer source type from URL/title without fetching the page."""

        text = f"{result.title} {result.url} {result.snippet}".lower()
        host = urlparse(result.url).netloc.lower()
        if "news.qq.com" in host or "dzplus.dzng.com" in host:
            return ResearchSourceType.NEWS
        if any(token in host for token in ("hongguo", "iqiyi", "youku")):
            return ResearchSourceType.OFFICIAL_PLATFORM
        if any(token in host for token in ("v.qq.com", "mgtv")):
            return ResearchSourceType.OFFICIAL_PLATFORM
        if any(token in text for token in ("youtube", "bilibili", "抖音", "douyin", "快手")):
            return ResearchSourceType.VIDEO
        if any(token in text for token in ("微博", "xiaohongshu", "小红书", "rednote")):
            return ResearchSourceType.SOCIAL
        if any(token in text for token in ("榜", "排行", "ranking", "top")):
            return ResearchSourceType.RANKING
        if any(token in text for token in ("news", "新闻", "ent", "媒体")):
            return ResearchSourceType.NEWS
        if result.source:
            return ResearchSourceType.SEARCH_RESULT
        return ResearchSourceType.OTHER


class ResearchEvidenceExtractor:
    """Extract candidate-specific research evidence from provider search results."""

    def extract(
        self,
        *,
        candidate_id: UUID,
        candidate_title: str,
        task_id: UUID | None,
        results: list[SearchResult],
        now: datetime | None = None,
    ) -> list[ResearchEvidence]:
        """Extract evidence without attributing page-level metrics to candidates."""

        collected_at = now or datetime.now(timezone.utc)
        evidence: list[ResearchEvidence] = []
        for result in results:
            source_type = SourceAuthority.infer_source_type(result)
            text = _combined_text(result)
            title_match = candidate_title in result.title
            body_match = candidate_title in text
            if not body_match:
                continue
            confidence = _confidence_for_source(source_type, title_match=title_match)
            evidence.append(
                ResearchEvidence(
                    candidate_id=candidate_id,
                    research_task_id=task_id,
                    source=result.source,
                    source_url=result.url,
                    source_title=result.title,
                    source_type=source_type,
                    published_at=result.published_at,
                    content=result.snippet,
                    snippet=result.snippet,
                    collected_at=collected_at,
                    evidence_type=ResearchEvidenceType.IDENTITY,
                    field="title",
                    value=candidate_title,
                    extraction_method="title_direct_match" if title_match else "snippet_mention",
                    confidence=confidence,
                    raw_metadata={
                        "provider": result.source,
                        "query": result.query,
                        "provider_rank": result.rank,
                        **result.metadata,
                    },
                )
            )
            evidence.extend(
                self._extract_attributes(
                    candidate_id=candidate_id,
                    task_id=task_id,
                    result=result,
                    candidate_title=candidate_title,
                    source_type=source_type,
                    confidence=confidence,
                    collected_at=collected_at,
                )
            )
        return evidence

    def _extract_attributes(
        self,
        *,
        candidate_id: UUID,
        task_id: UUID | None,
        result: SearchResult,
        candidate_title: str,
        source_type: ResearchSourceType,
        confidence: ResearchConfidence,
        collected_at: datetime,
    ) -> list[ResearchEvidence]:
        text = _combined_text(result)
        attributes: list[ResearchEvidence] = []
        for field, pattern in _FIELD_PATTERNS.items():
            match = pattern.search(text)
            if match is None:
                continue
            value = match.group(1).strip()
            if not _is_valid_attribute(field, value):
                continue
            attributes.append(
                self._make_evidence(
                    candidate_id=candidate_id,
                    task_id=task_id,
                    result=result,
                    source_type=source_type,
                    collected_at=collected_at,
                    field=field,
                    value=value,
                    evidence_type=(
                        ResearchEvidenceType.POPULARITY
                        if field == "ranking"
                        else ResearchEvidenceType.ATTRIBUTE
                    ),
                    extraction_method="candidate_context_pattern",
                    confidence=confidence,
                )
            )
        platform = _known_platform(text)
        if platform is not None:
            attributes.append(
                self._make_evidence(
                    candidate_id=candidate_id,
                    task_id=task_id,
                    result=result,
                    source_type=source_type,
                    collected_at=collected_at,
                    field="platform",
                    value=platform,
                    evidence_type=ResearchEvidenceType.ATTRIBUTE,
                    extraction_method="known_platform_mention",
                    confidence=confidence,
                )
            )
        views = _candidate_specific_views(candidate_title, text)
        if views is not None:
            attributes.append(
                self._make_evidence(
                    candidate_id=candidate_id,
                    task_id=task_id,
                    result=result,
                    source_type=source_type,
                    collected_at=collected_at,
                    field="views",
                    value=str(views),
                    evidence_type=ResearchEvidenceType.POPULARITY,
                    extraction_method="candidate_specific_metric_window",
                    confidence=confidence,
                )
            )
        elif _has_popularity_metric(text):
            attributes.append(
                self._make_evidence(
                    candidate_id=candidate_id,
                    task_id=task_id,
                    result=result,
                    source_type=source_type,
                    collected_at=collected_at,
                    field="popularity_context",
                    value="page_level_metric_rejected",
                    evidence_type=ResearchEvidenceType.POPULARITY,
                    extraction_method="page_level_metric_rejected",
                    confidence=ResearchConfidence.LOW,
                )
            )
        return attributes

    @staticmethod
    def _make_evidence(
        *,
        candidate_id: UUID,
        task_id: UUID | None,
        result: SearchResult,
        source_type: ResearchSourceType,
        collected_at: datetime,
        field: str,
        value: str,
        evidence_type: ResearchEvidenceType,
        extraction_method: str,
        confidence: ResearchConfidence,
    ) -> ResearchEvidence:
        return ResearchEvidence(
            candidate_id=candidate_id,
            research_task_id=task_id,
            source=result.source,
            source_url=result.url,
            source_title=result.title,
            source_type=source_type,
            published_at=result.published_at,
            content=result.snippet,
            snippet=result.snippet,
            collected_at=collected_at,
            evidence_type=evidence_type,
            field=field,
            value=value,
            extraction_method=extraction_method,
            confidence=confidence,
            raw_metadata={
                "provider": result.source,
                "query": result.query,
                "provider_rank": result.rank,
                **result.metadata,
            },
        )


class ResearchScoreCalculator:
    """Calculate an explainable research score from persisted evidence."""

    def calculate(
        self,
        *,
        candidate_id: UUID,
        evidence: list[ResearchEvidenceRecord],
        now: datetime | None = None,
    ) -> ResearchScore:
        """Calculate research score and confidence."""

        calculated_at = now or datetime.now(timezone.utc)
        usable_evidence = _score_eligible_evidence(evidence)
        independent_sources = _independent_source_keys(usable_evidence)
        popularity_values = [
            _safe_int(item.value) for item in evidence if item.field in _SCORE_FIELDS
        ]
        observed_popularity = [value for value in popularity_values if value is not None]
        popularity_score = _popularity_score(observed_popularity)
        cross_source_score = round(min(100.0, len(independent_sources) / 3 * 100), 2)
        valid_platforms = {
            item.value
            for item in evidence
            if item.field == "platform" and _is_valid_platform(item.value)
        }
        platform_score = 100.0 if valid_platforms else 0.0
        freshness_score = _research_freshness_score(usable_evidence, calculated_at)
        completeness_score = _completeness_score(usable_evidence)
        confidence_score = _evidence_confidence_score(usable_evidence)
        growth_score = 0.0
        total = round(
            0.25 * popularity_score
            + 0.10 * growth_score
            + 0.20 * cross_source_score
            + 0.10 * freshness_score
            + 0.15 * platform_score
            + 0.10 * completeness_score
            + 0.10 * confidence_score,
            2,
        )
        confidence = _research_confidence(usable_evidence, total)
        return ResearchScore(
            candidate_id=candidate_id,
            popularity_score=popularity_score,
            popularity_growth_score=growth_score,
            cross_source_confirmation_score=cross_source_score,
            freshness_score=freshness_score,
            platform_evidence_score=platform_score,
            content_completeness_score=completeness_score,
            evidence_confidence_score=confidence_score,
            research_score=total,
            research_confidence=confidence,
            score_breakdown={
                "popularity": {
                    "status": "OBSERVED" if observed_popularity else "UNKNOWN",
                    "value": max(observed_popularity) if observed_popularity else None,
                    "score": popularity_score,
                    "evidence_ids": _component_evidence_ids(evidence, _SCORE_FIELDS),
                },
                "popularity_growth": {
                    "status": "UNKNOWN",
                    "value": None,
                    "score": growth_score,
                    "evidence_ids": [],
                },
                "cross_source_confirmation": {
                    "status": "OBSERVED" if independent_sources else "UNKNOWN",
                    "independent_sources": sorted(independent_sources),
                    "score": cross_source_score,
                    "evidence_ids": _component_evidence_ids(usable_evidence, ("title",)),
                },
                "freshness": {
                    "status": "OBSERVED"
                    if any(item.published_at is not None for item in evidence)
                    else "UNKNOWN",
                    "score": freshness_score,
                    "evidence_ids": [
                        str(item.id) for item in evidence if item.published_at is not None
                    ],
                },
                "platform_evidence": {
                    "status": "OBSERVED" if valid_platforms else "UNKNOWN",
                    "platforms": sorted(valid_platforms),
                    "score": platform_score,
                    "evidence_ids": _component_evidence_ids(evidence, ("platform",)),
                },
                "content_completeness": {
                    "status": "OBSERVED" if evidence else "UNKNOWN",
                    "fields": sorted(_valid_profile_fields_from_evidence(usable_evidence)),
                    "score": completeness_score,
                    "evidence_ids": _component_evidence_ids(
                        usable_evidence, tuple(_profile_fields())
                    ),
                },
                "evidence_confidence": {
                    "status": "OBSERVED" if usable_evidence else "UNKNOWN",
                    "score": confidence_score,
                    "evidence_ids": [str(item.id) for item in usable_evidence],
                },
                "final": {"score": total, "confidence": confidence.value},
            },
            evidence_ids=[item.id for item in evidence],
            calculated_at=calculated_at,
        )


class ResearchService:
    """Orchestrates research task creation, execution, and profile enrichment."""

    def __init__(
        self,
        *,
        repository: ResearchRepository,
        search_provider: SearchProvider | None = None,
        extractor: ResearchEvidenceExtractor | None = None,
        score_calculator: ResearchScoreCalculator | None = None,
        max_retries: int = 3,
    ) -> None:
        self._repository = repository
        self._search_provider = search_provider
        self._extractor = extractor or ResearchEvidenceExtractor()
        self._score_calculator = score_calculator or ResearchScoreCalculator()
        self._max_retries = max_retries

    async def create_tasks_from_queue(self) -> list[ResearchTaskRecord]:
        """Create idempotent research tasks from discovery queue items."""

        tasks: list[ResearchTaskRecord] = []
        now = datetime.now(timezone.utc)
        for item in await self._repository.list_queue_items():
            task = await self.create_task_for_queue_item(item, now=now)
            tasks.append(task)
        return tasks

    async def create_task_for_candidate(self, candidate_id: UUID) -> ResearchTaskRecord:
        """Create or return the idempotent research task for a candidate."""

        candidate = await self._repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {candidate_id}")
        return await self._repository.upsert_task_for_candidate(
            candidate_id=candidate_id,
            queue_item_id=None,
            priority=ResearchTaskPriority.NORMAL,
            now=datetime.now(timezone.utc),
        )

    async def create_task_for_queue_item(
        self, item: DramaResearchQueueItemRecord, *, now: datetime | None = None
    ) -> ResearchTaskRecord:
        """Create or return the idempotent research task for a queue item."""

        priority = _priority_from_queue(item.priority)
        return await self._repository.upsert_task_for_candidate(
            candidate_id=item.drama_id,
            queue_item_id=item.id,
            priority=priority,
            now=now or datetime.now(timezone.utc),
        )

    async def retry_task(self, task_id: UUID) -> ResearchTaskRecord:
        """Mark a failed task as retrying so it can be run again."""

        task = await self._require_task(task_id)
        if task.status != ResearchTaskStatus.FAILED.value:
            raise ValueError("only FAILED research tasks can be retried")
        if task.attempt_count >= self._max_retries:
            return await self._repository.set_task_status(
                task,
                ResearchTaskStatus.BLOCKED,
                now=datetime.now(timezone.utc),
                error=f"max retries reached ({self._max_retries})",
            )
        return await self._repository.set_task_status(
            task,
            ResearchTaskStatus.RETRYING,
            now=datetime.now(timezone.utc),
        )

    async def run_task(self, task_id: UUID) -> ResearchRunResult:
        """Run one research task using the configured SearchProvider."""

        task = await self._require_task(task_id)
        if self._search_provider is None:
            raise ValueError("research execution requires a configured SearchProvider")
        candidate = await self._repository.get_candidate(task.candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {task.candidate_id}")
        task = await self._repository.claim_task_for_run(task.id, now=datetime.now(timezone.utc))
        try:
            await self._repository.add_evidence(
                _candidate_seed_evidence(candidate=candidate, task_id=task.id)
            )
            results = self._collect_sources(candidate)
            extracted = self._extractor.extract(
                candidate_id=candidate.id,
                candidate_title=candidate.canonical_title or candidate.normalized_title,
                task_id=task.id,
                results=results,
                now=datetime.now(timezone.utc),
            )
            for item in extracted:
                await self._repository.add_evidence(item)
            evidence = await self._repository.list_evidence(candidate.id)
            profile = await self._build_and_save_profile(candidate, evidence)
            await self._repository.set_task_status(
                task, ResearchTaskStatus.COMPLETED, now=datetime.now(timezone.utc)
            )
            return ResearchRunResult(task=task, profile=profile, evidence=evidence)
        except Exception as exc:
            await self._repository.set_task_status(
                task,
                ResearchTaskStatus.FAILED,
                now=datetime.now(timezone.utc),
                error=str(exc),
            )
            raise

    async def verify_candidate(self, candidate_id: UUID) -> ResearchProfileRecord:
        """Rebuild a profile from existing evidence without collecting new sources."""

        candidate = await self._repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {candidate_id}")
        evidence = await self._repository.list_evidence(candidate_id)
        return await self._build_and_save_profile(candidate, evidence)

    async def _build_and_save_profile(
        self, candidate: DramaCandidateRecord, evidence: list[ResearchEvidenceRecord]
    ) -> ResearchProfileRecord:
        score = self._score_calculator.calculate(candidate_id=candidate.id, evidence=evidence)
        conflicts = _detect_conflicts(evidence)
        status = _status_from(score, conflicts)
        field_evidence_ids = _field_evidence_ids(evidence)
        profile = ResearchProfile(
            candidate_id=candidate.id,
            title=candidate.normalized_title,
            canonical_title=candidate.canonical_title or candidate.normalized_title,
            platform=_preferred_field(evidence, "platform"),
            release_date=_preferred_field(evidence, "release_date"),
            status=_preferred_field(evidence, "status"),
            episode_count=_safe_int(_preferred_field(evidence, "episode_count")),
            genre=_preferred_field(evidence, "genre"),
            sub_genre=_preferred_field(evidence, "sub_genre"),
            lead_actor=_preferred_field(evidence, "lead_actor"),
            lead_actress=_preferred_field(evidence, "lead_actress"),
            production_company=_preferred_field(evidence, "production_company"),
            popularity=_popularity_payload(evidence),
            conflicts=conflicts,
            field_evidence_ids=field_evidence_ids,
            research_status=status,
            research_confidence=score.research_confidence,
            research_score=score.research_score,
            score_breakdown=score.score_breakdown,
            updated_at=score.calculated_at,
        )
        return await self._repository.upsert_profile(profile)

    def _collect_sources(self, candidate: DramaCandidateRecord) -> list[SearchResult]:
        title = candidate.canonical_title or candidate.normalized_title
        queries = [title, f"{title} 短剧", f"{title} 播放量 排名"]
        seen: set[str] = set()
        results: list[SearchResult] = []
        if self._search_provider is None:
            return results
        for query in queries:
            for result in self._search_provider.search(query, 5):
                if result.url in seen:
                    continue
                seen.add(result.url)
                results.append(result.with_query(query))
        return results

    async def _require_task(self, task_id: UUID) -> ResearchTaskRecord:
        task = await self._repository.get_task(task_id)
        if task is None:
            raise ValueError(f"research task not found: {task_id}")
        return task


def _priority_from_queue(priority: str) -> ResearchTaskPriority:
    if priority in {"P0", "P1", "P2"}:
        return ResearchTaskPriority.HIGH
    return ResearchTaskPriority.NORMAL


def _combined_text(result: SearchResult) -> str:
    return "\n".join(part for part in (result.title, result.snippet) if part)


def _candidate_seed_evidence(
    *, candidate: DramaCandidateRecord, task_id: UUID | None
) -> ResearchEvidence:
    title = candidate.canonical_title or candidate.normalized_title
    return ResearchEvidence(
        candidate_id=candidate.id,
        research_task_id=task_id,
        source="discovery_candidate",
        source_url=candidate.source_url,
        source_title=candidate.title,
        source_type=ResearchSourceType.SEARCH_RESULT,
        published_at=None,
        content=None,
        snippet=None,
        collected_at=datetime.now(timezone.utc),
        evidence_type=ResearchEvidenceType.IDENTITY,
        field="title",
        value=title,
        extraction_method="candidate_seed",
        confidence=ResearchConfidence.LOW,
        raw_metadata={"provider": "discovery_candidate", "query": None},
    )


def _candidate_specific_views(candidate_title: str, text: str) -> int | None:
    candidates: list[int] = []
    clauses = re.split(r"[。；;\n]", text)
    for clause in clauses:
        if candidate_title not in clause:
            continue
        for number, unit in _iter_popularity_metrics(clause):
            candidates.append(_parse_metric_number(number, unit))
    if not candidates:
        for match in _VIEW_PATTERN.finditer(text):
            left = max(0, match.start() - _METRIC_WINDOW)
            right = min(len(text), match.end() + _METRIC_WINDOW)
            window = text[left:right]
            if candidate_title in window:
                candidates.append(_parse_metric_number(match.group(1), match.group(2)))
    if not candidates:
        return None
    return max(candidates)


def _has_popularity_metric(text: str) -> bool:
    suffix_match = _VIEW_PATTERN.search(text) is not None
    label_match = _VIEW_LABEL_FIRST_PATTERN.search(text) is not None
    return suffix_match or label_match


def _iter_popularity_metrics(text: str) -> list[tuple[str, str | None]]:
    matches: list[tuple[str, str | None]] = []
    for pattern in (_VIEW_PATTERN, _VIEW_LABEL_FIRST_PATTERN):
        matches.extend((match.group(1), match.group(2)) for match in pattern.finditer(text))
    return matches


def _parse_metric_number(number_text: str, unit: str | None) -> int:
    number = float(number_text)
    normalized = (unit or "").lower()
    multiplier = 1
    if normalized in {"亿", "billion", "b"}:
        multiplier = 100_000_000 if normalized == "亿" else 1_000_000_000
    elif normalized in {"万"}:
        multiplier = 10_000
    elif normalized in {"千"}:
        multiplier = 1_000
    elif normalized in {"million", "m"}:
        multiplier = 1_000_000
    return int(number * multiplier)


def _known_platform(text: str) -> str | None:
    lowered = text.lower()
    for platform in _KNOWN_PLATFORMS:
        if platform.lower() in lowered or platform in text:
            return platform
    if "v.qq.com" in lowered:
        return "腾讯视频"
    if "iqiyi" in lowered:
        return "爱奇艺"
    if "youku" in lowered:
        return "优酷"
    if "hongguo" in lowered:
        return "红果"
    return None


def _is_valid_attribute(field: str, value: str) -> bool:
    if not value:
        return False
    if field == "episode_count":
        count = _safe_int(value)
        return count is not None and 1 <= count <= 300
    if field == "ranking":
        rank = _safe_int(value)
        return rank is not None and 1 <= rank <= 500
    if field == "genre":
        return value in _KNOWN_GENRES
    return True


def _confidence_for_source(
    source_type: ResearchSourceType, *, title_match: bool
) -> ResearchConfidence:
    if source_type in _STRONG_SOURCE_TYPES and title_match:
        return ResearchConfidence.MEDIUM
    if title_match:
        return ResearchConfidence.LOW
    return ResearchConfidence.LOW


def _source_type(value: str) -> ResearchSourceType:
    try:
        return ResearchSourceType(value)
    except ValueError:
        return ResearchSourceType.OTHER


def _safe_int(value: str | int | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _popularity_score(values: list[int]) -> float:
    if not values:
        return 0.0
    return round(min(100.0, log10(max(values) + 1) / 8 * 100), 2)


def _research_freshness_score(evidence: list[ResearchEvidenceRecord], now: datetime) -> float:
    dates = [item.published_at for item in evidence if item.published_at is not None]
    if not dates:
        return 0.0
    newest = max(dates)
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (now - newest).total_seconds() / 86_400)
    return round(max(0.0, min(100.0, 100 - age_days * 2)), 2)


def _completeness_score(evidence: list[ResearchEvidenceRecord]) -> float:
    fields = {
        item.field
        for item in evidence
        if item.field in _profile_fields() and _is_valid_persisted_attribute(item.field, item.value)
    }
    core_fields = {"title", "platform", "episode_count", "genre", "views", "ranking"}
    return round(len(fields & core_fields) / len(core_fields) * 100, 2)


def _evidence_confidence_score(evidence: list[ResearchEvidenceRecord]) -> float:
    if not evidence:
        return 0.0
    weights = {
        ResearchConfidence.HIGH.value: 100.0,
        ResearchConfidence.MEDIUM.value: 70.0,
        ResearchConfidence.LOW.value: 35.0,
        ResearchConfidence.INSUFFICIENT_DATA.value: 0.0,
    }
    deduped = _dedupe_by_independent_source_and_field(evidence)
    authority = [SourceAuthority.weight(_source_type(item.source_type)) for item in deduped]
    confidence = [weights.get(item.confidence, 0.0) for item in deduped]
    return round((max(authority) + max(confidence)) / 2, 2)


def _score_eligible_evidence(
    evidence: list[ResearchEvidenceRecord],
) -> list[ResearchEvidenceRecord]:
    return [
        item
        for item in evidence
        if item.field != "popularity_context" and item.source != "discovery_candidate"
    ]


def _research_confidence(
    evidence: list[ResearchEvidenceRecord], score: float
) -> ResearchConfidence:
    independent_sources = _independent_source_keys(
        [item for item in evidence if item.field != "popularity_context"]
    )
    source_types = {_source_type(item.source_type) for item in evidence}
    if len(independent_sources) >= 3 and source_types & _STRONG_SOURCE_TYPES:
        return ResearchConfidence.HIGH
    if len(independent_sources) >= 2 or (source_types & _STRONG_SOURCE_TYPES and score >= 40):
        return ResearchConfidence.MEDIUM
    if evidence:
        return ResearchConfidence.LOW
    return ResearchConfidence.INSUFFICIENT_DATA


def _detect_conflicts(evidence: list[ResearchEvidenceRecord]) -> list[ConflictResolution]:
    grouped: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for item in evidence:
        if item.field in {"title", "popularity_context"}:
            continue
        if not _is_valid_persisted_attribute(item.field, item.value):
            continue
        grouped[item.field][item.value].append(_source_key(item))
    conflicts: list[ConflictResolution] = []
    for field, values in grouped.items():
        if len(values) <= 1:
            continue
        preferred = _preferred_value(field, evidence)
        sources = [url for urls in values.values() for url in urls]
        conflicts.append(
            ConflictResolution(
                field=field,
                values=sorted(values),
                sources=sources,
                resolution=preferred,
                resolution_confidence=_resolution_confidence(field, evidence),
                selection_reason=(
                    "selected by extraction method, source authority, confidence, freshness"
                ),
            )
        )
    return conflicts


def _preferred_field(evidence: list[ResearchEvidenceRecord], field: str) -> str | None:
    return _preferred_value(field, evidence)


def _preferred_value(field: str, evidence: list[ResearchEvidenceRecord]) -> str | None:
    candidates = [
        item
        for item in evidence
        if item.field == field and _is_valid_persisted_attribute(field, item.value)
    ]
    if not candidates:
        return None
    candidates.sort(
        key=lambda item: (
            _extraction_method_weight(item.extraction_method),
            SourceAuthority.weight(_source_type(item.source_type)),
            _confidence_sort_value(item.confidence),
            item.published_at or item.collected_at,
            item.collected_at,
        ),
        reverse=True,
    )
    return candidates[0].value


def _is_valid_persisted_attribute(field: str, value: str) -> bool:
    if field == "platform":
        return _is_valid_platform(value)
    return _is_valid_attribute(field, value)


def _is_valid_platform(value: str) -> bool:
    return value in _KNOWN_PLATFORMS


def _profile_fields() -> set[str]:
    return {
        "title",
        "platform",
        "release_date",
        "status",
        "episode_count",
        "genre",
        "sub_genre",
        "lead_actor",
        "lead_actress",
        "production_company",
        "views",
        "likes",
        "comments",
        "shares",
        "ranking",
    }


def _field_evidence_ids(evidence: list[ResearchEvidenceRecord]) -> dict[str, list[UUID]]:
    field_ids: dict[str, list[UUID]] = {}
    for field in _profile_fields():
        ids = [
            item.id
            for item in evidence
            if item.field == field and _is_valid_persisted_attribute(field, item.value)
        ]
        if ids:
            field_ids[field] = ids
    return field_ids


def _valid_profile_fields_from_evidence(evidence: list[ResearchEvidenceRecord]) -> set[str]:
    return {
        item.field
        for item in evidence
        if item.field in _profile_fields() and _is_valid_persisted_attribute(item.field, item.value)
    }


def _component_evidence_ids(
    evidence: list[ResearchEvidenceRecord], fields: tuple[str, ...]
) -> list[str]:
    return [
        str(item.id)
        for item in evidence
        if item.field in fields and _is_valid_persisted_attribute(item.field, item.value)
    ]


def _dedupe_by_independent_source_and_field(
    evidence: list[ResearchEvidenceRecord],
) -> list[ResearchEvidenceRecord]:
    best: dict[tuple[str, str], ResearchEvidenceRecord] = {}
    for item in evidence:
        if item.field == "popularity_context":
            continue
        key = (_source_key(item), item.field)
        existing = best.get(key)
        if existing is None or _evidence_sort_key(item) > _evidence_sort_key(existing):
            best[key] = item
    return list(best.values())


def _independent_source_keys(evidence: list[ResearchEvidenceRecord]) -> set[str]:
    return {_source_key(item) for item in evidence}


def _source_key(item: ResearchEvidenceRecord) -> str:
    host = urlparse(item.source_url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host or item.source_url


def _evidence_sort_key(item: ResearchEvidenceRecord) -> tuple[int, int, int, datetime]:
    return (
        _extraction_method_weight(item.extraction_method),
        SourceAuthority.weight(_source_type(item.source_type)),
        _confidence_sort_value(item.confidence),
        item.published_at or item.collected_at,
    )


def _extraction_method_weight(method: str) -> int:
    return _EXTRACTION_METHOD_PRIORITY.get(method, 20)


def _resolution_confidence(
    field: str, evidence: list[ResearchEvidenceRecord]
) -> ResearchConfidence:
    selected = [
        item
        for item in evidence
        if item.field == field and _is_valid_persisted_attribute(field, item.value)
    ]
    if not selected:
        return ResearchConfidence.INSUFFICIENT_DATA
    best = max(selected, key=_evidence_sort_key)
    if _source_type(best.source_type) in _STRONG_SOURCE_TYPES and best.confidence == "MEDIUM":
        return ResearchConfidence.MEDIUM
    return ResearchConfidence.LOW


def _confidence_sort_value(value: str) -> int:
    return {
        ResearchConfidence.HIGH.value: 3,
        ResearchConfidence.MEDIUM.value: 2,
        ResearchConfidence.LOW.value: 1,
        ResearchConfidence.INSUFFICIENT_DATA.value: 0,
    }.get(value, 0)


def _popularity_payload(evidence: list[ResearchEvidenceRecord]) -> dict[str, object]:
    payload: dict[str, object] = {}
    for field in ("views", "likes", "comments", "shares", "ranking"):
        value = _preferred_value(field, evidence)
        if value is not None:
            payload[field] = _safe_int(value) if field != "ranking_period" else value
    rejected = [item.source_url for item in evidence if item.field == "popularity_context"]
    if rejected:
        payload["rejected_page_level_metrics"] = rejected
    return payload


def _status_from(score: ResearchScore, conflicts: list[ConflictResolution]) -> ResearchStatus:
    if conflicts:
        return ResearchStatus.CONFLICTED
    if score.research_confidence is ResearchConfidence.INSUFFICIENT_DATA:
        return ResearchStatus.LOW_CONFIDENCE
    if score.research_confidence is ResearchConfidence.HIGH and score.research_score >= 60:
        return ResearchStatus.READY
    if score.research_confidence in {ResearchConfidence.HIGH, ResearchConfidence.MEDIUM}:
        return ResearchStatus.VERIFIED
    return ResearchStatus.LOW_CONFIDENCE

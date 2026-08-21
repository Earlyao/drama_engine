"""Extract drama candidates and evidence from public search results."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from drama_engine.discovery.normalizer import DramaNormalizer
from drama_engine.discovery.quality import CandidateQualityScorer
from drama_engine.discovery.search import SearchResult
from drama_engine.schemas.discovery import (
    CandidateQualification,
    DramaCandidate,
    DramaSourceSignal,
    EvidenceConfidence,
    MeasurementType,
    SearchResultType,
)

_TITLE_PATTERNS = (
    re.compile(r"《([^》]{2,30})》"),
    re.compile(r"[「『\"]([^」』\"]{2,30})[」』\"]"),
    re.compile(r"热榜[:：]\s*([\u4e00-\u9fa5A-Za-z0-9]{2,20}?)(?:登顶|进入|位列|，|。|\s|$)"),
    re.compile(
        r"(?:热播|热门|爆款)短剧[:：]?\s*([\u4e00-\u9fa5A-Za-z0-9]{2,20}?)(?:全集|完整版|登顶|热播|爆火|，|。|\s|$)"
    ),
)
_LIST_MARKER_PATTERN = re.compile(r"(?:包括|推荐|盘点|榜单|排行)[:：]?([^。；;]+)")
_SPLIT_PATTERN = re.compile(r"[、/]+")
_GENERIC_TITLE_TOKENS = (
    "短剧",
    "热榜",
    "热门",
    "热播",
    "排行榜",
    "排行",
    "排名",
    "名称",
    "题材",
    "类型",
    "剧名",
    "周榜",
    "热力榜",
    "榜单",
    "全集",
    "完整版",
    "免费观看",
    "在线观看",
    "红果",
    "抖音",
    "快手",
    "电影",
    "电视剧",
    "新闻",
    "数据来源",
    "平台方",
    "承制方",
    "发布方",
    "我要认领",
    "都市",
    "逆袭",
    "男频",
    "女频",
    "萌宝",
    "家庭",
    "言情",
    "现代",
    "重生",
    "穿越",
    "古风",
    "系统",
    "神医",
    "种田",
    "异能",
    "豪门",
    "奇幻",
    "年代",
    "古装",
    "玄幻",
    "微短剧",
)
_NOISE_SUBSTRINGS = (
    "剧场",
    "传媒",
    "科技",
    "文化",
    "APP",
    "电影",
    "新闻",
    "DataEye",
    "百度",
    "搜索",
    "分析",
    "工具",
    "功能",
    "用户",
    "体验",
    "推荐榜",
    "占比",
    "短剧热榜",
    "短剧周榜",
    "排行榜",
    "数据来源",
    "触发词",
    "如果遇到",
    "温馨提示",
    "开发者",
    "运营者",
    "备案号",
    "Windows",
    "短剧",
    "红果",
    "更多",
    "评论",
    "来自",
    "动画",
    "十大短剧",
    "安卓",
    "Android",
    "漫剧",
    "应用宝",
    "影音播放",
    "电子书",
    "小说",
    "视频",
    "安装",
    "下载",
    "MyDrama",
    "Bianews",
    "鞭牛士",
    "报告",
    "阅读器",
    "当之无愧",
    "赘婿",
    "霸总",
    "剧名示例",
    "高分",
    "NetShort",
    "内的视频",
    "下载",
    "播放量",
    "热度值",
    "收入",
    "来源",
    "作者",
    "本文",
    "首页",
    "分类",
    "下一页",
    "上一页",
)
_RANK_PATTERN = re.compile(r"(?:第|排行|排名|位列|热榜)\s*([0-9一二三四五六七八九十]+)")
_VIEWS_PATTERN = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(万|亿)?\s*(?:播放量|播放|观看|浏览)")
_RANKING_DOMAINS = ("ranking", "weekly", "top", "榜")
_EXTRACTION_WEIGHTS = {
    "headline_direct": 100.0,
    "table_row": 95.0,
    "structured_metadata": 90.0,
    "pattern": 60.0,
    "metric_line": 60.0,
    "list_marker": 40.0,
    "title_segment": 20.0,
}
_KNOWN_PLATFORMS = ("爱奇艺", "腾讯视频", "优酷", "红果", "抖音", "快手", "YouTube", "Netflix")
_PLATFORM_PAGE_TOKENS = ("红果短剧", "爱奇艺短剧", "抖音短剧", "快手短剧")
_DATE_PATTERNS = (
    re.compile(r"^[0-9]{1,2}月[0-9]{1,2}日[-—~至][0-9]{1,2}月[0-9]{1,2}日$"),
    re.compile(r"^[0-9]{4}年[0-9]{1,2}月$"),
    re.compile(r"^[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}$"),
)
_RANKING_MARKERS = (
    "风云榜",
    "热度排行",
    "热播榜",
    "周榜",
    "月榜",
    "排名",
    "榜单",
    "Top 10",
    "TOP10",
)
_GENERIC_PAGE_PATTERNS = (
    "免费短剧全集无广告",
    "热门短剧推荐",
    "2026热门短剧",
    "短剧大全",
    "短剧全集",
    "热播短剧",
)
_EDITORIAL_SENTENCE_MARKERS = (
    "节奏",
    "剧情",
    "推荐",
    "盘点",
    "观后感",
    "太好看",
    "值得",
    "粉碎",
    "规训",
)


@dataclass(frozen=True)
class SearchResultObservation:
    """Qualified provenance record for one search result or extracted title."""

    query: str
    result: SearchResult
    qualification: CandidateQualification


@dataclass(frozen=True)
class ExtractedDramaEvidence:
    """Candidate plus source signal extracted from one search result."""

    candidate: DramaCandidate
    signal: DramaSourceSignal


class DramaCandidateExtractor:
    """Deterministically extract probable short-drama candidates from search results."""

    def __init__(
        self,
        normalizer: DramaNormalizer | None = None,
        quality_scorer: CandidateQualityScorer | None = None,
        min_candidate_quality: float = 50.0,
    ) -> None:
        self._normalizer = normalizer or DramaNormalizer()
        self._quality_scorer = quality_scorer or CandidateQualityScorer(self._normalizer)
        self._min_candidate_quality = min_candidate_quality
        self.rejected_count = 0
        self.observations: list[SearchResultObservation] = []

    def extract(
        self,
        *,
        results_by_query: dict[str, list[SearchResult]],
        observed_at: datetime | None = None,
    ) -> list[ExtractedDramaEvidence]:
        """Extract candidates and evidence from query-grouped search results."""

        observed = observed_at or datetime.now(timezone.utc)
        self.rejected_count = 0
        self.observations = []
        occurrences: dict[
            str,
            list[
                tuple[str, str, SearchResult, float, CandidateQualification, int | None, int | None]
            ],
        ] = defaultdict(list)
        for query, results in results_by_query.items():
            for result in results:
                extracted_titles = self._extract_titles(result)
                if not extracted_titles:
                    qualification = self._qualify_non_drama_result(result)
                    self.observations.append(SearchResultObservation(query, result, qualification))
                    self.rejected_count += 1
                    continue
                for title, method, extracted_rank, extracted_views in extracted_titles:
                    canonical_title = self._normalizer.normalize_title(title)
                    quality = self._quality_scorer.score(
                        raw_title=result.title,
                        candidate_title=title,
                        source_url=result.url,
                    )
                    if quality.score < self._min_candidate_quality:
                        qualification = CandidateQualification(
                            result_type=SearchResultType.UNKNOWN,
                            extracted_title=canonical_title,
                            confidence=round(quality.score / 100, 2),
                            rejection_reason="low_candidate_quality",
                            extraction_method=method,
                        )
                        self.observations.append(
                            SearchResultObservation(query, result, qualification)
                        )
                        self.rejected_count += 1
                        continue
                    qualification = CandidateQualification(
                        result_type=SearchResultType.DRAMA,
                        extracted_title=canonical_title,
                        confidence=round(quality.score / 100, 2),
                        extraction_method=method,
                    )
                    self.observations.append(SearchResultObservation(query, result, qualification))
                    occurrences[canonical_title].append(
                        (
                            query,
                            title,
                            result,
                            quality.score,
                            qualification,
                            extracted_rank,
                            extracted_views,
                        )
                    )

        extracted: list[ExtractedDramaEvidence] = []
        for normalized_title, grouped in occurrences.items():
            domains = {urlparse(result.url).netloc for _, _, result, _, _, _, _ in grouped}
            queries = {query for query, _, _, _, _, _, _ in grouped}
            for (
                query,
                raw_candidate_title,
                result,
                candidate_quality,
                qualification,
                extracted_rank,
                extracted_views,
            ) in grouped:
                evidence_score = self._evidence_score(
                    result=result,
                    query_count=len(queries),
                    domain_count=len(domains),
                    observed_at=observed,
                )
                confidence = confidence_for_evidence_score(evidence_score)
                candidate = DramaCandidate(
                    title=normalized_title,
                    normalized_title=normalized_title,
                    raw_title=result.title,
                    canonical_title=normalized_title,
                    candidate_quality=candidate_quality,
                    genre=None,
                    source=result.source,
                    source_url=result.url,
                    discovered_at=observed,
                    discovery_query=query,
                    metadata={
                        "provider": result.source,
                        "result_title": result.title,
                        "raw_candidate_title": raw_candidate_title,
                        "extraction_method": qualification.extraction_method,
                        "qualification_confidence": qualification.confidence,
                    },
                )
                assigned_rank = (
                    extracted_rank
                    if extracted_rank is not None
                    else self._extract_rank(
                        result,
                        qualification.extraction_method,
                        raw_candidate_title,
                    )
                )
                assigned_views = self._extract_views(
                    result,
                    qualification.extraction_method,
                    raw_candidate_title,
                    extracted_views,
                )
                measurement_type = _measurement_type(
                    assigned_rank=assigned_rank,
                    assigned_views=assigned_views,
                    result=result,
                    group_size=len(grouped),
                )
                popularity_value = assigned_views or assigned_rank
                popularity_attribution = _popularity_attribution(
                    measurement_type=measurement_type, popularity_value=popularity_value
                )
                popularity_reason = _popularity_reason(
                    measurement_type=measurement_type, method=qualification.extraction_method
                )
                signal = DramaSourceSignal(
                    drama_title=normalized_title,
                    source=result.source,
                    source_url=result.url,
                    rank=assigned_rank,
                    views=assigned_views,
                    likes=_optional_int(result.metadata.get("likes")),
                    comments=_optional_int(result.metadata.get("comments")),
                    shares=_optional_int(result.metadata.get("shares")),
                    published_at=result.published_at,
                    observed_at=observed,
                    raw_metadata={"search_result": result.metadata, "result_title": result.title},
                    discovery_query=query,
                    snippet=result.snippet,
                    evidence_score=evidence_score,
                    confidence=confidence,
                    provider=result.source,
                    extraction_method=qualification.extraction_method,
                    extraction_weight=_EXTRACTION_WEIGHTS.get(
                        qualification.extraction_method or "", 20.0
                    ),
                    measurement_type=measurement_type,
                    popularity_value=popularity_value,
                    popularity_attribution=popularity_attribution,
                    popularity_reason=popularity_reason,
                )
                extracted.append(ExtractedDramaEvidence(candidate=candidate, signal=signal))
        return extracted

    @staticmethod
    def _extract_titles(result: SearchResult) -> list[tuple[str, str, int | None, int | None]]:
        text = f"{result.title} {result.snippet}"
        if "短剧" not in text and "热榜" not in text and "周榜" not in text and "|" not in text:
            return []

        title_classification = _classify_non_drama_text(
            title=_clean_title_candidate(result.title),
            text=text,
            domain=urlparse(result.url).netloc.lower(),
        )
        has_explicit_extraction_context = any(
            token in text for token in ("《", "」", "』", "|", "热播短剧", "播放量")
        )
        if (
            title_classification
            in {
                SearchResultType.PLATFORM,
                SearchResultType.CATEGORY,
                SearchResultType.GENRE,
                SearchResultType.DATE_RANGE,
                SearchResultType.NAVIGATION,
            }
            and not has_explicit_extraction_context
        ):
            return []

        titles: list[tuple[str, str, int | None, int | None]] = []
        titles.extend(
            (title, "table_row", rank, views) for title, rank, views in _extract_table_titles(text)
        )
        titles.extend(
            (title, "metric_line", None, None) for title in _extract_metric_line_titles(text)
        )
        for pattern in _TITLE_PATTERNS:
            for match in pattern.finditer(text):
                candidate = _clean_title_candidate(match.group(1))
                if _is_probable_drama_title(candidate):
                    method = (
                        "headline_direct"
                        if match.start() < len(result.title)
                        and _has_candidate_specific_binding(
                            candidate_title=candidate,
                            text=result.title,
                            require_metric=True,
                        )
                        else "pattern"
                    )
                    titles.append((candidate, method, None, None))

        if "|" not in text:
            for marker_match in _LIST_MARKER_PATTERN.finditer(text):
                for part in _SPLIT_PATTERN.split(marker_match.group(1)):
                    candidate = _clean_title_candidate(part)
                    if _is_probable_drama_title(candidate):
                        titles.append((candidate, "list_marker", None, None))

        if not titles:
            for segment in re.split(r"[-_|｜:：]", result.title):
                candidate = _clean_title_candidate(segment)
                if _is_probable_drama_title(candidate):
                    titles.append((candidate, "title_segment", None, None))

        return list(dict.fromkeys(titles))

    @staticmethod
    def _qualify_non_drama_result(result: SearchResult) -> CandidateQualification:
        title = _clean_title_candidate(result.title)
        text = f"{result.title} {result.snippet}"
        domain = urlparse(result.url).netloc.lower()
        result_type = _classify_non_drama_text(title=title, text=text, domain=domain)
        return CandidateQualification(
            result_type=result_type,
            confidence=0.95 if result_type is not SearchResultType.UNKNOWN else 0.5,
            rejection_reason=result_type.value.lower(),
        )

    @staticmethod
    def _extract_rank(
        result: SearchResult,
        extraction_method: str | None = None,
        candidate_title: str | None = None,
    ) -> int | None:
        if extraction_method in {"metric_line", "list_marker", "title_segment"}:
            return None
        text = f"{result.title} {result.snippet}"
        metadata_rank = _optional_int(result.metadata.get("rank"))
        metadata_views = _optional_int(result.metadata.get("views"))
        if (
            metadata_rank is not None
            and _has_candidate_specific_binding(
                candidate_title=candidate_title,
                text=result.title,
                require_metric=False,
            )
            and metadata_views is not None
        ):
            return metadata_rank
        if _extract_candidate_bound_views(candidate_title=candidate_title, text=text) is not None:
            return _extract_candidate_bound_rank(candidate_title=candidate_title, text=text)
        return None

    @staticmethod
    def _extract_views(
        result: SearchResult,
        extraction_method: str | None = None,
        candidate_title: str | None = None,
        extracted_views: int | None = None,
    ) -> int | None:
        if extracted_views is not None:
            return extracted_views
        if extraction_method in {"list_marker", "title_segment", "metric_line"}:
            return None
        metadata_views = _optional_int(result.metadata.get("views"))
        if metadata_views is not None and _has_candidate_specific_binding(
            candidate_title=candidate_title,
            text=result.title,
            require_metric=False,
        ):
            return metadata_views
        text = f"{result.title} {result.snippet}"
        if not _has_candidate_specific_binding(
            candidate_title=candidate_title,
            text=text,
            require_metric=True,
        ):
            return None
        return _extract_candidate_bound_views(candidate_title=candidate_title, text=text)

    def _evidence_score(
        self,
        *,
        result: SearchResult,
        query_count: int,
        domain_count: int,
        observed_at: datetime,
    ) -> int:
        score = 0
        text = f"{result.title} {result.snippet}"
        domain = urlparse(result.url).netloc.lower()
        is_ranking_source = (
            any(token in domain for token in _RANKING_DOMAINS)
            or result.metadata.get("source_type") == "ranking"
        )
        if is_ranking_source:
            score += 20
        if any(token in text for token in ("排行", "排名", "热榜", "周榜", "登顶", "位列")):
            score += 15
        if _extract_page_level_metric(result) is not None:
            score += 15
        if any(token in text for token in ("2026", "本周", "当前", "最新", "周榜")):
            score += 10
        if domain_count > 1:
            score += 10
        if query_count > 1:
            score += 10
        if any(token in text for token in ("抖音", "红果", "快手", "平台")):
            score += 10
        if result.published_at is not None or observed_at is not None:
            score += 10
        return max(0, min(100, score))


def confidence_for_evidence_score(score: int) -> EvidenceConfidence:
    """Classify evidence confidence from a deterministic score."""

    if score >= 80:
        return EvidenceConfidence.HIGH
    if score >= 50:
        return EvidenceConfidence.MEDIUM
    return EvidenceConfidence.LOW


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, str)):
        return int(value)
    return None


def _parse_rank(value: str) -> int | None:
    if value.isdigit():
        return int(value)
    numerals = {
        "一": 1,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    return numerals.get(value)


def _has_candidate_specific_binding(
    *, candidate_title: str | None, text: str, require_metric: bool
) -> bool:
    if candidate_title is None or candidate_title not in text:
        return False
    clauses = _candidate_clauses(candidate_title=candidate_title, text=text)
    if not clauses:
        return False
    if require_metric:
        return any(
            _extract_candidate_bound_views(candidate_title=candidate_title, text=clause)
            for clause in clauses
        )
    return any(not _has_multiple_title_mentions(clause) for clause in clauses)


def _extract_candidate_bound_rank(candidate_title: str | None, text: str) -> int | None:
    if candidate_title is None:
        return None
    for clause in _candidate_clauses(candidate_title=candidate_title, text=text):
        if _has_multiple_title_mentions(clause):
            continue
        match = _RANK_PATTERN.search(clause)
        if match:
            return _parse_rank(match.group(1))
        if any(token in clause for token in ("榜首", "第一", "第1", "TOP1", "Top1", "top1")):
            return 1
    return None


def _extract_candidate_bound_views(candidate_title: str | None, text: str) -> int | None:
    if candidate_title is None:
        return None
    for clause in _candidate_clauses(candidate_title=candidate_title, text=text):
        if _has_multiple_title_mentions(clause):
            continue
        metric = _extract_views_from_text(clause)
        if metric is not None:
            return metric
    return None


def _candidate_clauses(candidate_title: str, text: str) -> list[str]:
    separators = r"[。！？!?；;\n]"
    return [clause for clause in re.split(separators, text) if candidate_title in clause]


def _has_multiple_title_mentions(text: str) -> bool:
    quoted_titles = set(re.findall(r"《([^》]{2,30})》", text))
    list_like = "、" in text and len(quoted_titles) >= 1
    return len(quoted_titles) > 1 or list_like


def _clean_title_candidate(value: str) -> str:
    candidate = value.strip(" 《》<>「」『』\"'：:，,。；;（）()[]【】|#`")
    candidate = re.sub(r"^.*[：:](?=[\u4e00-\u9fa5A-Za-z0-9])", "", candidate).strip()
    candidate = re.sub(r"\s+", "", candidate)
    candidate = re.sub(r"上架[0-9-]+$", "", candidate).strip()
    candidate = re.sub(r"(短剧)?(全集|完整版|免费观看|在线观看|大结局)$", "", candidate).strip()
    candidate = re.sub(r"^(短剧|热播|热门|爆款)", "", candidate).strip()
    return candidate


def _is_probable_drama_title(value: str) -> bool:
    if not value or len(value) < 2 or len(value) > 24:
        return False
    if _is_date_range(value) or _is_platform_title(value):
        return False
    if any(token in value for token in _RANKING_MARKERS):
        return False
    if any(token in value for token in _GENERIC_PAGE_PATTERNS):
        return False
    if _looks_editorial_sentence(value):
        return False
    if not re.search(r"[一-龥]", value):
        return False
    if any(token == value for token in _GENERIC_TITLE_TOKENS):
        return False
    if "|" in value:
        return False
    if any(bracket in value for bracket in ("《", "》", "「", "」", "『", "』")):
        return False
    if any(token in value for token in _NOISE_SUBSTRINGS):
        return False
    if re.search(r"^[0-9.]+$", value):
        return False
    if value.startswith(("--", "_", "-", "榜")):
        return False
    return True


def _classify_non_drama_text(title: str, text: str, domain: str) -> SearchResultType:
    if _is_date_range(title):
        return SearchResultType.DATE_RANGE
    if any(token in title for token in _RANKING_MARKERS):
        return SearchResultType.RANKING
    if _is_platform_title(title) or any(
        token.lower() in domain for token in ("iqiyi", "youtube", "netflix")
    ):
        return SearchResultType.PLATFORM
    if title in _GENERIC_TITLE_TOKENS:
        if title in {
            "奇幻",
            "年代",
            "现代",
            "古装",
            "玄幻",
            "都市",
            "言情",
            "逆袭",
            "重生",
            "短剧",
            "微短剧",
        }:
            return SearchResultType.GENRE
        return SearchResultType.CATEGORY
    if any(token in title for token in _GENERIC_PAGE_PATTERNS):
        return SearchResultType.NAVIGATION
    if _looks_editorial_sentence(title) or any(
        token in text for token in _EDITORIAL_SENTENCE_MARKERS
    ):
        return SearchResultType.ARTICLE
    if any(token in title for token in _NOISE_SUBSTRINGS):
        return SearchResultType.NAVIGATION
    return SearchResultType.UNKNOWN


def _is_date_range(value: str) -> bool:
    return any(pattern.match(value) for pattern in _DATE_PATTERNS)


def _is_platform_title(value: str) -> bool:
    normalized = value.strip().lower()
    return any(platform.lower() == normalized for platform in _KNOWN_PLATFORMS) or any(
        token.lower() in normalized for token in _PLATFORM_PAGE_TOKENS
    )


def _looks_editorial_sentence(value: str) -> bool:
    if len(value) >= 24:
        return True
    if len([part for part in re.split(r"[，,。！？!？；;]", value) if part]) >= 3:
        return True
    if re.search(r"(的|了|把|将).{4,}(给|让|使|被)", value):
        return True
    if re.search(r"第[一二三四五六七八九十0-9]+", value) and "，" in value:
        return True
    return False


def _extract_table_titles(text: str) -> list[tuple[str, int | None, int | None]]:
    titles: list[tuple[str, int | None, int | None]] = []
    for line in text.splitlines():
        if "|" not in line:
            continue
        cells = [cell.strip() for cell in line.split("|") if cell.strip()]
        if len(cells) < 2:
            continue
        for index, cell in enumerate(cells[:-1]):
            if cell.isdigit():
                candidate = _clean_title_candidate(cells[index + 1])
                if _is_probable_drama_title(candidate):
                    row_views = _row_metric_after_title(cells[index + 2 :])
                    titles.append((candidate, int(cell), row_views))
                break
    return titles


def _extract_metric_line_titles(text: str) -> list[str]:
    titles: list[str] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines[:-1]):
        candidate = _clean_title_candidate(line)
        next_line = lines[index + 1].replace(",", "")
        if next_line.isdigit() and _is_probable_drama_title(candidate):
            titles.append(candidate)
    return titles


def _row_metric_after_title(cells: list[str]) -> int | None:
    for cell in cells:
        cleaned = cell.replace(",", "").strip()
        if cleaned.isdigit():
            value = int(cleaned)
            if value >= 1000:
                return value
    return None


def _measurement_type(
    *, assigned_rank: int | None, assigned_views: int | None, result: SearchResult, group_size: int
) -> MeasurementType:
    if assigned_rank is not None or assigned_views is not None:
        return MeasurementType.DIRECT_MEASURED
    if _extract_page_level_metric(result) is not None:
        return MeasurementType.CONTEXT_MEASURED
    if group_size > 0:
        return MeasurementType.ESTIMATED
    return MeasurementType.INSUFFICIENT_DATA


def _extract_page_level_metric(result: SearchResult) -> int | None:
    return _optional_int(result.metadata.get("views")) or _extract_views_from_text(result.snippet)


def _extract_views_from_text(text: str) -> int | None:
    match = _VIEWS_PATTERN.search(text)
    if match is None:
        match = re.search(
            r"(?:播放量|播放|观看|浏览)(?:突破|超|达|达到)?\s*([0-9]+(?:\.[0-9]+)?)\s*(万|亿)?",
            text,
        )
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2)
    if unit == "亿":
        number *= 100_000_000
    elif unit == "万":
        number *= 10_000
    return int(number)


def _popularity_attribution(
    *, measurement_type: MeasurementType, popularity_value: int | None
) -> str | None:
    if popularity_value is None:
        return None
    if measurement_type is MeasurementType.DIRECT_MEASURED:
        return "ACCEPTED"
    return "REJECTED"


def _popularity_reason(measurement_type: MeasurementType, method: str | None) -> str | None:
    if measurement_type is MeasurementType.DIRECT_MEASURED:
        return f"candidate-specific metric via {method}"
    if measurement_type is MeasurementType.CONTEXT_MEASURED:
        return "page-level metric, not candidate-specific"
    if measurement_type is MeasurementType.ESTIMATED:
        return "candidate mention without reliable popularity metric"
    return "no reliable popularity evidence"

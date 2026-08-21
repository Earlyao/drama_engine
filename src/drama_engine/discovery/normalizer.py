"""Deterministic drama title normalization."""

from __future__ import annotations

import re

from opencc import OpenCC  # type: ignore[import-untyped]

_SUFFIX_PATTERNS = (
    r"\(全集\)$",
    r"（全集）$",
    r"\(完整版\)$",
    r"（完整版）$",
    r"\s*完整版$",
    r"\s*全集$",
    r"\s*全集免费观看$",
    r"\s*全集免费在线观看$",
    r"\s*免费在线观看$",
    r"\s*免费观看$",
)

_OPENCC = OpenCC("t2s")


class DramaNormalizer:
    """Normalize drama identities without using an LLM."""

    def normalize_title(self, title: str) -> str:
        """Return a canonical simplified-Chinese title for duplicate detection."""

        normalized = _OPENCC.convert(title.strip())
        normalized = normalized.strip("《》<>「」『』\"' ")
        normalized = normalized.replace(",", "，")
        normalized = re.sub(r"\s+", " ", normalized)
        normalized = re.sub(r"上架[0-9-]+$", "", normalized).strip()
        for pattern in _SUFFIX_PATTERNS:
            normalized = re.sub(pattern, "", normalized, flags=re.IGNORECASE).strip()
        normalized = normalized.strip("《》<>「」『』\"' ")
        if not normalized:
            raise ValueError("title must not normalize to an empty string")
        return normalized

"""Filesystem-backed versioned prompt registry."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType


class PromptRegistryError(Exception):
    """Base class for prompt registry errors."""


class PromptNotFoundError(PromptRegistryError):
    """Raised when a requested prompt file is not registered or does not exist."""


class PromptRenderError(PromptRegistryError):
    """Raised when a prompt template cannot be rendered safely."""


@dataclass(frozen=True)
class PromptMetadata:
    """Application-level prompt metadata."""

    agent_type: str
    version: str
    prompt_text: str


DEFAULT_PROMPT_MANIFEST: Mapping[tuple[str, str], str] = MappingProxyType(
    {
        ("drama_dna_extractor", "v1"): "dna/v1.txt",
        ("story_generator", "v1"): "generation/v1.txt",
        ("hook_judge", "v1"): "judges/hook_v1.txt",
        ("novelty_judge", "v1"): "judges/novelty_v1.txt",
        ("emotion_judge", "v1"): "judges/emotion_v1.txt",
        ("production_judge", "v1"): "judges/production_v1.txt",
        ("retention_judge", "v1"): "judges/retention_v1.txt",
        ("jury", "v1"): "jury/v1.txt",
        ("reviser", "v1"): "revision/v1.txt",
    }
)

_VARIABLE_PATTERN = re.compile(r"{{\s*([A-Za-z_][A-Za-z0-9_]*)\s*}}")


class PromptRegistry:
    """Load and render versioned prompts from the filesystem."""

    def __init__(
        self,
        *,
        base_path: Path | None = None,
        manifest: Mapping[tuple[str, str], str] | None = None,
    ) -> None:
        self._base_path = base_path or Path(__file__).resolve().parent
        self._manifest = dict(manifest or DEFAULT_PROMPT_MANIFEST)

    def load(self, agent_type: str, version: str) -> str:
        """Load prompt text for an agent type and version."""

        return self.load_metadata(agent_type, version).prompt_text

    def exists(self, agent_type: str, version: str) -> bool:
        """Return whether a registered prompt exists on disk."""

        try:
            self._resolve_path(agent_type, version)
        except PromptNotFoundError:
            return False
        return True

    def load_metadata(self, agent_type: str, version: str) -> PromptMetadata:
        """Load prompt text with deterministic metadata."""

        normalized_agent_type = self._normalize_agent_type(agent_type)
        normalized_version = self._normalize_version(version)
        path = self._resolve_path(normalized_agent_type, normalized_version)
        prompt_text = path.read_text(encoding="utf-8")
        if not prompt_text.strip():
            raise PromptNotFoundError(
                f"Prompt {normalized_agent_type}/{normalized_version} is empty"
            )
        return PromptMetadata(
            agent_type=normalized_agent_type,
            version=normalized_version,
            prompt_text=prompt_text,
        )

    def render(self, agent_type: str, version: str, variables: Mapping[str, object]) -> str:
        """Render a prompt with safe {{variable}} replacement."""

        metadata = self.load_metadata(agent_type, version)

        def replace(match: re.Match[str]) -> str:
            variable_name = match.group(1)
            if variable_name not in variables:
                raise PromptRenderError(f"Missing prompt variable: {variable_name}")
            return str(variables[variable_name])

        return _VARIABLE_PATTERN.sub(replace, metadata.prompt_text)

    def _resolve_path(self, agent_type: str, version: str) -> Path:
        """Resolve a prompt path from the centralized manifest."""

        normalized_agent_type = self._normalize_agent_type(agent_type)
        normalized_version = self._normalize_version(version)
        relative_path = self._manifest.get((normalized_agent_type, normalized_version))
        if relative_path is None:
            raise PromptNotFoundError(
                f"Prompt not found for agent_type={normalized_agent_type!r}, "
                f"version={normalized_version!r}"
            )
        path = self._base_path / relative_path
        if not path.is_file():
            raise PromptNotFoundError(
                f"Prompt file is missing for agent_type={normalized_agent_type!r}, "
                f"version={normalized_version!r}"
            )
        return path

    @staticmethod
    def _normalize_agent_type(agent_type: str) -> str:
        """Normalize agent type keys in one place."""

        normalized = agent_type.strip().lower()
        if not normalized:
            raise PromptNotFoundError("agent_type must not be empty")
        return normalized

    @staticmethod
    def _normalize_version(version: str) -> str:
        """Normalize prompt version keys in one place."""

        normalized = version.strip().lower()
        if not normalized:
            raise PromptNotFoundError("version must not be empty")
        return normalized

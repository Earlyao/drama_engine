"""Tests for the versioned filesystem prompt registry."""

from __future__ import annotations

from pathlib import Path

import pytest

from drama_engine.prompts import (
    PromptMetadata,
    PromptNotFoundError,
    PromptRegistry,
    PromptRenderError,
)


def test_existing_prompt_loads() -> None:
    registry = PromptRegistry()

    prompt = registry.load("drama_dna_extractor", "v1")

    assert "Role: Drama DNA Extractor." in prompt
    assert "structured output schema" in prompt


def test_missing_prompt_fails() -> None:
    registry = PromptRegistry()

    with pytest.raises(PromptNotFoundError, match="novelty_judge"):
        registry.load("novelty_judge", "v99")

    assert registry.exists("novelty_judge", "v99") is False


def test_correct_version_loads() -> None:
    registry = PromptRegistry()

    assert registry.exists("hook_judge", "v1") is True
    prompt = registry.load("hook_judge", "v1")

    assert "Role: Hook Judge." in prompt
    assert "production feasibility" in prompt


def test_prompt_rendering(tmp_path: Path) -> None:
    prompt_file = tmp_path / "custom.txt"
    prompt_file.write_text(
        "You are evaluating {{candidate_title}} for {{agent_type}}.", encoding="utf-8"
    )
    registry = PromptRegistry(
        base_path=tmp_path,
        manifest={("custom_agent", "v1"): "custom.txt"},
    )

    rendered = registry.render(
        "custom_agent",
        "v1",
        {"candidate_title": "Clockmaker", "agent_type": "HookJudge"},
    )

    assert rendered == "You are evaluating Clockmaker for HookJudge."


def test_missing_variable_fails(tmp_path: Path) -> None:
    prompt_file = tmp_path / "custom.txt"
    prompt_file.write_text("Evaluate {{candidate_title}} and {{missing_value}}.", encoding="utf-8")
    registry = PromptRegistry(
        base_path=tmp_path,
        manifest={("custom_agent", "v1"): "custom.txt"},
    )

    with pytest.raises(PromptRenderError, match="missing_value"):
        registry.render("custom_agent", "v1", {"candidate_title": "Clockmaker"})


def test_no_arbitrary_code_execution(tmp_path: Path) -> None:
    prompt_file = tmp_path / "custom.txt"
    prompt_file.write_text(
        "Value: {{dangerous}} and code-like text {{ __import__ }}.", encoding="utf-8"
    )
    registry = PromptRegistry(
        base_path=tmp_path,
        manifest={("custom_agent", "v1"): "custom.txt"},
    )

    rendered = registry.render(
        "custom_agent",
        "v1",
        {
            "dangerous": "{{not_evaluated}}",
            "__import__": "literal only",
        },
    )

    assert "{{not_evaluated}}" in rendered
    assert "literal only" in rendered
    assert "Value:" in rendered


def test_prompt_metadata_is_deterministic() -> None:
    registry = PromptRegistry()

    metadata = registry.load_metadata(" Hook_Judge ", " V1 ")

    assert metadata == PromptMetadata(
        agent_type="hook_judge",
        version="v1",
        prompt_text=registry.load("hook_judge", "v1"),
    )


def test_empty_prompt_file_fails(tmp_path: Path) -> None:
    prompt_file = tmp_path / "empty.txt"
    prompt_file.write_text("   ", encoding="utf-8")
    registry = PromptRegistry(base_path=tmp_path, manifest={("empty_agent", "v1"): "empty.txt"})

    with pytest.raises(PromptNotFoundError, match="empty"):
        registry.load("empty_agent", "v1")

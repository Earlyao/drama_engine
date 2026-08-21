"""Drama DNA extraction agent."""

from __future__ import annotations

from dataclasses import dataclass

from drama_engine.agents.base import AgentInputError
from drama_engine.llm import LLMClient, LLMResult, ModelRouter, ModelTier
from drama_engine.prompts import PromptRegistry
from drama_engine.schemas import DramaDNA

AGENT_TYPE = "drama_dna_extractor"
PROMPT_VERSION = "v1"
DEFAULT_MAX_SCRIPT_CHARS = 200_000


@dataclass(frozen=True)
class DramaDNAExtractor:
    """Extract abstract Drama DNA from a source short-drama script."""

    llm_client: LLMClient
    model_router: ModelRouter
    prompt_registry: PromptRegistry
    prompt_version: str = PROMPT_VERSION
    max_script_chars: int = DEFAULT_MAX_SCRIPT_CHARS

    async def run(self, source_script: str) -> DramaDNA:
        """Execute DNA extraction and return the validated DramaDNA."""

        return await self.extract(source_script)

    async def extract(self, source_script: str) -> DramaDNA:
        """Extract Drama DNA from a source script."""

        result = await self.extract_result(source_script)
        return result.parsed_output

    async def extract_result(self, source_script: str) -> LLMResult[DramaDNA]:
        """Extract Drama DNA and return provider-independent LLM metadata."""

        script = self._validate_source_script(source_script)
        prompt = self.prompt_registry.load(AGENT_TYPE, self.prompt_version)
        route = self.model_router.get_route(AGENT_TYPE, tier=ModelTier.STRONG)
        return await self.llm_client.generate_structured(
            system_prompt=prompt,
            user_prompt=self._build_user_prompt(script),
            output_schema=DramaDNA,
            model=route.model,
            metadata={
                "agent_type": AGENT_TYPE,
                "prompt_version": self.prompt_version,
                "model_tier": route.tier.value,
                "provider": route.provider,
            },
        )

    def _validate_source_script(self, source_script: str) -> str:
        """Validate the source script before sending it to the LLM client."""

        if not isinstance(source_script, str):
            raise AgentInputError("source_script must be a string")
        script = source_script.strip()
        if not script:
            raise AgentInputError("source_script must not be empty")
        if len(script) < 20 or self._has_too_few_words(script):
            raise AgentInputError(
                "source_script is too short or malformed for Drama DNA extraction"
            )
        if len(script) > self.max_script_chars:
            raise AgentInputError(
                "source_script exceeds the configured extraction context limit; "
                "context-window management is not implemented yet"
            )
        return script

    @staticmethod
    def _has_too_few_words(script: str) -> bool:
        """Return whether script appears obviously malformed."""

        return len(script.split()) < 5

    @staticmethod
    def _build_user_prompt(source_script: str) -> str:
        """Build the concise user prompt containing the source script."""

        return (
            "Analyze the following source short-drama script as copyrighted analysis input. "
            "Extract abstract narrative mechanisms only; do not copy dialogue or proper nouns.\n\n"
            "SOURCE SCRIPT:\n"
            f"{source_script}"
        )

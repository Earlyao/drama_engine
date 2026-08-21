"""Insert a minimal synthetic demo dataset into the development database."""

from __future__ import annotations

import asyncio
from decimal import Decimal

from drama_engine.db.models import (
    AgentEvaluation,
    DramaDNA,
    DramaSample,
    Episode,
    LLMRun,
    PromptVersion,
    StoryCandidate,
    StoryProject,
)
from drama_engine.db.session import AsyncSessionLocal


async def seed_demo() -> None:
    """Create one synthetic record for each TASK-003 persistence concept."""

    async with AsyncSessionLocal() as session:
        sample = DramaSample(
            title="Synthetic Second Chance Chef",
            genre="urban fantasy",
            source_type="synthetic_demo",
            script_text=(
                "A synthetic sample about ambition, family pressure, and a magical recipe box."
            ),
            episode_count=3,
            target_audience="young adult",
            sample_metadata={"synthetic": True},
        )
        session.add(sample)
        await session.flush()

        dna = DramaDNA(
            sample_id=sample.id,
            version="v1",
            hook_dna={"opening_question": "Why did the recipe glow?"},
            conflict_dna={"core_pressure": "career versus family duty"},
            emotion_dna={"arc": ["shame", "hope", "resolve"]},
            reveal_dna={"cadence": "one family secret per episode"},
            cliffhanger_dna={"pattern": "new ingredient reveals a hidden memory"},
            character_dna={"protagonist": "underestimated craftsperson"},
            production_dna={"locations": ["kitchen", "market"]},
            forbidden_elements=["real drama names", "copied dialogue"],
            confidence=Decimal("0.850"),
        )
        session.add(dna)
        await session.flush()

        project = StoryProject(
            name="Synthetic Memory Bakery",
            genre="urban fantasy",
            target_audience="young adult",
            dna_id=dna.id,
            constraints={"max_locations": 3},
            status="draft",
        )
        session.add(project)
        await session.flush()

        candidate = StoryCandidate(
            project_id=project.id,
            candidate_index=1,
            version="v1",
            title="The Bakery That Remembers",
            logline=(
                "An apprentice baker discovers pastries that reveal customers' forgotten regrets."
            ),
            world={"setting": "small coastal city"},
            protagonist={"role": "apprentice baker", "flaw": "avoids confrontation"},
            characters=[{"role": "mentor"}, {"role": "estranged sibling"}],
            hidden_agenda="The mentor is protecting the recipe book from a buyer.",
            core_conflict="Healing others forces the protagonist to face their own regret.",
            mystery_engine="Each pastry exposes one incomplete memory.",
            reveal_engine={"frequency": "episode"},
            emotion_engine={"primary": "catharsis"},
            episode_engine="A new customer brings a new memory puzzle.",
            production_constraints={"crowd_scenes": False},
            status="draft",
        )
        session.add(candidate)
        await session.flush()

        prompt = PromptVersion(
            agent_type="HookJudge",
            version="v1",
            prompt_text="Synthetic demo prompt for judging hook strength.",
        )
        session.add(prompt)

        evaluation = AgentEvaluation(
            project_id=project.id,
            candidate_id=candidate.id,
            agent_type="HookJudge",
            score=Decimal("8.25"),
            strengths=["clear curiosity gap"],
            weaknesses=["stakes can escalate faster"],
            risks=["could become repetitive"],
            recommendations=["vary the memory trigger"],
            details={"first_10_seconds": "strong"},
            prompt_version="v1",
            model="synthetic-model",
        )
        session.add(evaluation)

        llm_run = LLMRun(
            project_id=project.id,
            candidate_id=candidate.id,
            agent_type="HookJudge",
            provider="synthetic",
            model="synthetic-model",
            prompt_version="v1",
            input_tokens=100,
            output_tokens=50,
            estimated_cost=Decimal("0.000000"),
            latency_ms=10,
            status="succeeded",
            request_metadata={"demo": True},
            response_metadata={"demo": True},
        )
        session.add(llm_run)

        episode = Episode(
            project_id=project.id,
            episode_number=1,
            version="v1",
            starting_state="The bakery is failing.",
            new_information="The recipe book responds to regret.",
            conflict="A customer refuses to revisit an old apology.",
            reveal="The mentor has used the book before.",
            emotion_peak="The customer reconciles with their daughter.",
            cliffhanger="A pastry shows the protagonist's own memory.",
            target_state="The protagonist decides to investigate the book.",
            script="Synthetic demo script fragment only.",
            score=Decimal("8.00"),
            status="draft",
        )
        session.add(episode)

        await session.commit()


if __name__ == "__main__":
    asyncio.run(seed_demo())

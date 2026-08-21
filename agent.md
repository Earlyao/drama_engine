# AGENTS.md

## Project

This repository implements `drama-engine`, a multi-agent AI system for
analyzing short dramas, extracting reusable Drama DNA, generating original
story candidates, evaluating them with independent judges, ranking candidates,
and generating/refining pilot episodes.

The goal is not to imitate existing dramas.

The goal is to learn abstract narrative mechanisms from existing dramas and
transfer those mechanisms into original story worlds.

---

# 1. Core Product Principle

The system must distinguish between:

1. Source Material
2. Abstract Drama DNA
3. Story World
4. Original Story Candidate
5. Agent Evaluation
6. Story State
7. Episode Script

Never treat a source drama as a direct generation template.

The system must extract abstract narrative patterns rather than copy:
- characters
- names
- dialogue
- settings
- distinctive plot events
- unique twists
- copyrighted expression

---

# 2. V0.1 Scope

V0.1 implements:

Input:
- one or more short-drama scripts
- optional genre
- optional target audience
- optional production constraints

Pipeline:

Source Script
    -> Drama DNA Extraction
    -> Story Candidate Generation
    -> Multi-Agent Evaluation
    -> Ranking
    -> Winner Selection
    -> 5-Episode Pilot Generation

V0.1 does NOT implement:
- video generation
- image generation
- voice generation
- automatic editing
- social media publishing
- production analytics
- reinforcement learning

Do not implement future features unless explicitly requested.

---

# 3. Engineering Principles

## 3.1 Structured outputs

Every LLM agent must return a validated Pydantic model.

Never rely on free-form LLM output for internal state.

Bad:

    response = llm(prompt)

Good:

    result = llm.generate_structured(
        schema=DramaDNA,
        prompt=prompt
    )

---

## 3.2 Deterministic orchestration

Business logic must live in Python.

Do not allow an LLM to decide:
- database schema
- workflow routing
- score aggregation
- retry policy
- threshold logic
- persistence rules

LLMs provide semantic judgments.

Python controls execution.

---

## 3.3 Agent isolation

Each judge must have an independent responsibility.

Judges must not see the scores or conclusions of other judges unless
explicitly required by the Jury stage.

The following agents are independent:

- HookJudge
- NoveltyJudge
- EmotionJudge
- ProductionJudge
- RetentionJudge

The Jury receives their outputs only after all independent evaluations
are complete.

---

## 3.4 No hidden state

Every important pipeline step must produce a persisted record.

At minimum record:
- project_id
- agent_type
- prompt_version
- model
- input token count if available
- output token count if available
- latency
- result
- validation status
- error information

---

# 4. Agent Responsibilities

## DramaDNAExtractor

Input:
- source drama script

Output:
- DramaDNA

Purpose:
Extract abstract reusable narrative mechanisms.

Must NOT:
- summarize only the plot
- copy dialogue
- copy character names
- generate a remake

---

## StoryGenerator

Input:
- DramaDNA
- user constraints
- forbidden elements

Output:
- StoryCandidate

Purpose:
Generate original story worlds using the abstract DNA.

The generator should deliberately vary:
- profession
- setting
- protagonist type
- conflict source
- social environment
- mystery mechanism

---

## HookJudge

Evaluate:
- first 3 seconds
- first 10 seconds
- episode opening question
- immediate conflict
- curiosity gap

Do not evaluate production feasibility.

---

## NoveltyJudge

Evaluate:
- cliché risk
- source similarity risk
- originality of story world
- originality of protagonist motivation
- originality of mystery mechanism

Do not reward complexity for its own sake.

---

## EmotionJudge

Evaluate:
- emotional progression
- emotional variety
- escalation
- payoff
- emotional fatigue

---

## ProductionJudge

Evaluate:
- scene count
- character count
- location count
- crowd complexity
- action complexity
- VFX complexity
- continuity difficulty
- AI generation feasibility

---

## RetentionJudge

Evaluate:
- episode engine
- long-term escalation
- mystery sustainability
- reveal frequency
- story engine burnout
- ability to sustain 20-30 episodes

---

## Jury

Jury does NOT rewrite the story.

It:
- aggregates evaluations
- applies weighted scoring
- identifies critical risks
- ranks candidates
- selects top candidates

---

## Reviser

The Reviser receives:
- story candidate
- judge feedback

It produces:
- revised story candidate

It must preserve:
- core story identity
- useful DNA
- strong elements

It should fix:
- critical weaknesses
- cliché patterns
- weak character agency
- weak escalation

---

# 5. Scoring

Default weights:

Hook: 0.20
Novelty: 0.15
Emotion: 0.15
Production: 0.10
Retention: 0.25
Character: 0.05
Escalation: 0.10

Total = 1.00

Do not silently change weights.

Weights must live in configuration.

---

# 6. Quality Gates

Candidate generation:
- exactly 10 candidates by default

Cheap filtering:
- reject malformed candidates
- reject schema-invalid candidates
- reject empty loglines

Evaluation:
- all required judges must complete

Winner:
- must pass minimum score threshold

Default:
- final_score >= 7.5

If no candidate passes:
- do not fabricate a winner
- return `NO_PASS`
- trigger regeneration or human review

---

# 7. LLM Usage

Use the Responses API for model interactions.

All LLM calls must go through the internal abstraction:

    LLMClient

Agents must never instantiate vendor SDK clients directly.

Bad:

    OpenAI(...)

inside an agent.

Good:

    llm_client.generate_structured(...)

This allows model/provider replacement later.

---

# 8. Model Routing

Model selection belongs to ModelRouter.

Do not hardcode model names inside agents.

The router should support:

- cheap
- standard
- strong

Example:

cheap:
classification, validation, simple extraction

standard:
candidate generation

strong:
DNA extraction, novelty judgment, jury, revision

The exact model mapping belongs in configuration.

---

# 9. Prompt Management

Prompts are version-controlled files.

Do not embed long prompts directly inside Python source files.

Example:

    prompts/
      dna/v1.txt
      generation/v1.txt
      judges/novelty_v1.txt

Every LLM run must record the prompt version.

Prompt changes must be testable.

---

# 10. Database

Use PostgreSQL.

Use:
- SQLAlchemy 2.x
- Alembic

Do not use raw SQL inside application services unless necessary.

JSONB may be used for:
- agent outputs
- flexible DNA structures
- evaluation details

Relational columns must be used for:
- IDs
- status
- timestamps
- model
- prompt version
- scores
- relationships

---

# 11. Testing

Every new feature must include tests.

Required:
- Pydantic schema tests
- agent parsing tests
- score aggregation tests
- database repository tests
- pipeline integration tests

LLM calls should not be required for normal unit tests.

Use mocked LLM responses.

At least one end-to-end integration test must run with deterministic fake LLM outputs.

---

# 12. Error Handling

Never silently swallow exceptions.

Classify:
- validation error
- LLM error
- timeout
- rate limit
- database error
- pipeline error

Transient LLM failures may be retried.

Do not retry semantic validation failures indefinitely.

Maximum default retries: 2.

---

# 13. Observability

Every agent run should record:
- run ID
- agent
- project
- candidate
- model
- prompt version
- start time
- end time
- latency
- input tokens
- output tokens
- estimated cost
- status

Logging must not include API keys.

---

# 14. Coding Style

Use:
- Python type hints
- Pydantic v2
- async where appropriate
- small functions
- explicit dependencies
- dependency injection for services

Avoid:
- global mutable state
- giant service classes
- giant prompt strings
- circular imports
- hidden singleton state

---

# 15. API Design

API responses should use Pydantic schemas.

Never expose SQLAlchemy models directly from FastAPI routes.

Routes call services.

Services call repositories and agents.

Preferred layering:

API
 -> Service
 -> Agent / Repository
 -> Infrastructure

---

# 16. CLI

Provide CLI commands for local validation.

Examples:

    drama dna extract
    drama stories generate
    drama stories evaluate
    drama stories rank
    drama pilot generate
    drama pipeline run

---

# 17. Data Privacy

Do not commit:
- API keys
- private scripts
- user-uploaded copyrighted material
- production credentials

`.env` must never be committed.

Only synthetic/demo data may be committed.

---

# 18. Copyright / Source Material

Source scripts are analysis inputs.

Do not build functionality whose purpose is to reproduce source scripts.

The generation pipeline should transform source material into abstract
narrative patterns and generate substantially different story worlds.

---

# 19. Git Discipline

Make small, focused commits.

Do not mix:
- schema changes
- unrelated refactoring
- UI changes
- prompt changes

in one commit unless necessary.

Before declaring work complete:

1. run formatting
2. run type checks
3. run unit tests
4. run integration tests
5. inspect git diff

---

# 20. Definition of Done

A task is not complete when the code merely exists.

It is complete when:

- implementation exists
- schemas validate
- tests pass
- errors are handled
- database migrations exist if required
- documentation is updated
- no secrets are committed
- the pipeline can be executed locally

---

# 21. Codex Working Rules

Before implementing a task:

1. inspect the repository
2. read this AGENTS.md
3. inspect relevant modules
4. identify existing abstractions
5. make the smallest coherent change
6. run relevant tests
7. inspect the diff
8. report what changed and what remains

Do not rewrite working code without a concrete reason.

Do not introduce a framework merely because it is popular.

Prefer simple explicit orchestration over premature abstraction.

The system is an experimental research product.

Correctness, observability, reproducibility and evaluation are more important
than architectural sophistication.
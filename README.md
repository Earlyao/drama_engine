# drama-engine

`drama-engine` is an AI short-drama analysis and generation engine. This repository currently contains the production-oriented Python foundation and centralized configuration system only. Domain models, LLM clients, agents, workflows, prompts, and business logic are intentionally not implemented yet.

## Local setup

Use Python 3.12.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install '.[dev]'
```

## Environment variables

Configuration is centralized in `src/drama_engine/config/settings.py` and loaded with `pydantic-settings` from environment variables. Copy `.env.example` to `.env` for local development and replace placeholders locally. Do not commit `.env`.

Supported variables:

- `APP_NAME` — service name, defaults to `drama-engine`
- `ENVIRONMENT` — `development`, `test`, or `production`
- `DEBUG` — boolean debug mode
- `LOG_LEVEL` — `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`
- `DATABASE_URL` — async PostgreSQL SQLAlchemy URL, for example `postgresql+asyncpg://drama:drama@localhost:5432/drama_engine`
- `REDIS_URL` — optional Redis URL
- `OPENAI_API_KEY` — optional; not required to import or test the app
- `DEFAULT_MODEL` — optional default model name
- `LLM_REQUEST_TIMEOUT_SECONDS` — provider request timeout in seconds
- `LLM_MAX_RETRIES` — maximum retry count for transient LLM provider errors
- `LLM_PROVIDER` — LLM provider name, currently `openai`
- `LLM_CHEAP_MODEL` — configured model for cheap routing tier
- `LLM_STANDARD_MODEL` — configured model for standard routing tier
- `LLM_STRONG_MODEL` — configured model for strong routing tier
- `HOT_SCORE_P0_THRESHOLD` / `HOT_SCORE_P1_THRESHOLD` / `HOT_SCORE_P2_THRESHOLD` — discovery queue priority thresholds
- `WEB_SEARCH_PROVIDER` — public web discovery provider; `mock`, `brave`, and `tavily` are supported
- `WEB_SEARCH_API_KEY` — API key for the configured real search provider
- `TAVILY_API_KEY` — optional Tavily-specific API key alias
- `WEB_SEARCH_ENDPOINT` — optional provider endpoint override
- `WEB_SEARCH_TIMEOUT_SECONDS` / `WEB_SEARCH_MAX_RETRIES` — web search request controls
- `WEB_DISCOVERY_QUERIES` — `|`-separated default web discovery queries

Secrets are represented with Pydantic secret types and must not be printed or committed.

## Run tests and checks

```bash
ruff check .
ruff format --check .
mypy .
pytest
```





## Prompt registry

Versioned prompt files live in `src/drama_engine/prompts/` and are loaded by `PromptRegistry`. Prompt lookup is keyed by `agent_type` and `version`; missing prompts fail explicitly and rendering uses safe `{{variable}}` replacement without code execution.

## Model routing

Model selection is centralized in `src/drama_engine/llm/model_router.py`. Future agents should request a `ModelRoute` from `ModelRouter` and pass `route.model` to the `LLMClient`; the router does not execute LLM requests. Configure tier model names with `LLM_CHEAP_MODEL`, `LLM_STANDARD_MODEL`, and `LLM_STRONG_MODEL`.

## LLM client

The internal LLM abstraction lives in `src/drama_engine/llm/`. Agents should depend on the `LLMClient` interface and receive clients by dependency injection. The first provider implementation is `OpenAIResponsesLLMClient`, which reads `OPENAI_API_KEY` from Settings and does not initialize the vendor SDK at module import time. Normal unit tests use `FakeLLMClient` and do not call OpenAI.

## Database migrations

The PostgreSQL persistence layer uses SQLAlchemy 2.x models and Alembic migrations.

```bash
alembic upgrade head
alembic downgrade base
```

A synthetic development seed script is available:

```bash
python scripts/seed_demo.py
```

The seed data is artificial and does not contain real copyrighted drama scripts.

## Start FastAPI locally

```bash
uvicorn drama_engine.api.main:app --reload
```

Health check:

```bash
curl http://localhost:8000/health
```

## Start Docker Compose

```bash
docker compose up --build
```

## Hot drama discovery

Run local fixture-based discovery:

```bash
drama discover --source manual --file tests/fixtures/discovery_candidates.json
```

See `docs/hot-drama-discovery.md` for architecture, scoring, source-adapter limitations, and queue lifecycle.

Public web discovery is documented in `docs/public-web-discovery.md`.



RUN_DISCOVERY=1 EPISODES=1-3 USE_LLM=1 bash scripts/run_drama_pipeline.sh
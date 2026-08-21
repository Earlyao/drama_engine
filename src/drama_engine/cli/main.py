"""Command-line entry point for drama-engine."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from drama_engine.config.settings import get_settings
from drama_engine.db.models import (
    DramaCandidateRecord,
    DramaHotScoreRecord,
    DramaResearchQueueItemRecord,
    ResearchEvidenceRecord,
)
from drama_engine.db.repositories.candidate_dna import CandidateDNARepository
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.creation_pipeline import CreationPipelineRepository
from drama_engine.db.repositories.discovery import DiscoveryRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.db.session import AsyncSessionLocal
from drama_engine.discovery import (
    ManualDiscoverySource,
    SearchProviderConfigurationError,
    SearchProviderRequestError,
    WebSearchDiscoverySource,
    create_search_provider,
    effective_search_endpoint,
)
from drama_engine.discovery.audit import (
    QueueAuditResult,
    QueuedCandidateEvidenceBundle,
    audit_queue_candidates,
)
from drama_engine.discovery.quality import CandidateQualityScorer
from drama_engine.discovery.sources import DiscoverySource
from drama_engine.llm.base import LLMClient
from drama_engine.llm.deepseek_client import DeepSeekChatLLMClient
from drama_engine.llm.openai_client import OpenAIResponsesLLMClient
from drama_engine.services.candidate_dna_service import CandidateDNAService
from drama_engine.services.candidate_evaluation_service import CandidateEvaluationService
from drama_engine.services.creation_pipeline_service import (
    CreationPipelineService,
    parse_episode_range,
)
from drama_engine.services.discovery_service import DatabaseDiscoveryService
from drama_engine.services.research_service import ResearchService

DEFAULT_DISCOVERY_FIXTURE = Path("tests/fixtures/discovery_candidates.json")
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


class CLIError(Exception):
    """Expected CLI user-facing error."""


def main() -> None:
    """Run the CLI."""

    argv = sys.argv[1:]
    if argv and argv[0] == "drama":
        argv = argv[1:]
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        asyncio.run(_dispatch(args, parser))
    except CLIError as exc:
        print(f"Error: {exc}")
    except SearchProviderConfigurationError as exc:
        print(f"Configuration error: {exc}")
    except SearchProviderRequestError as exc:
        print(f"Search provider error: {exc}")
    except SQLAlchemyError as exc:
        print(f"Database error: {exc.__class__.__name__}: {exc}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="drama")
    subparsers = parser.add_subparsers(dest="command")

    discover = subparsers.add_parser("discover")
    discover.add_argument("--source", choices=["manual", "web"], default="manual")
    discover.add_argument("--file", type=Path, default=DEFAULT_DISCOVERY_FIXTURE)
    discover.add_argument("--query", action="append")
    discover.add_argument("--limit", type=int, default=20)
    discover.add_argument("--debug", action="store_true")

    config = subparsers.add_parser("config")
    config_subparsers = config.add_subparsers(dest="subcommand")
    config_subparsers.add_parser("show")

    discovery = subparsers.add_parser("discovery")
    discovery_subparsers = discovery.add_subparsers(dest="subcommand")
    discovery_reset = discovery_subparsers.add_parser("reset")
    discovery_reset.add_argument("--yes", action="store_true")
    discovery_audit_queue = discovery_subparsers.add_parser("audit-queue")
    discovery_audit_queue.add_argument("--limit", type=int, default=100)
    discovery_audit_queue.add_argument("--priority", choices=["P0", "P1", "P2", "P3"])
    discovery_audit_queue.add_argument("--json", action="store_true")

    discovery_run = subparsers.add_parser("discovery-run")
    discovery_run_subparsers = discovery_run.add_subparsers(dest="subcommand")
    discovery_run_show = discovery_run_subparsers.add_parser("show")
    discovery_run_show.add_argument("id")
    discovery_run_candidates = discovery_run_subparsers.add_parser("candidates")
    discovery_run_candidates.add_argument("id")

    candidates = subparsers.add_parser("candidates")
    candidates_subparsers = candidates.add_subparsers(dest="subcommand")
    candidates_list = candidates_subparsers.add_parser("list")
    candidates_list.add_argument("--priority", choices=["P0", "P1", "P2", "P3"])
    candidates_list.add_argument("--limit", type=int, default=20)
    candidates_list.add_argument("--run-id")
    candidates_cleanup = candidates_subparsers.add_parser("cleanup")
    candidates_cleanup.add_argument("--apply", action="store_true")
    candidates_cleanup.add_argument("--dry-run", action="store_true")

    candidate = subparsers.add_parser("candidate")
    candidate_subparsers = candidate.add_subparsers(dest="subcommand")
    candidate_show = candidate_subparsers.add_parser("show")
    candidate_show.add_argument("id")
    candidate_evaluate = candidate_subparsers.add_parser("evaluate")
    candidate_evaluate.add_argument("id")
    candidate_evaluation = candidate_subparsers.add_parser("evaluation")
    evaluation_dest = "evaluation_command"
    candidate_evaluation_subparsers = candidate_evaluation.add_subparsers(dest=evaluation_dest)
    candidate_evaluation_subparsers.add_parser("list")
    candidate_evaluation_show = candidate_evaluation_subparsers.add_parser("show")
    candidate_evaluation_show.add_argument("id")

    dna = subparsers.add_parser("dna")
    dna_subparsers = dna.add_subparsers(dest="subcommand")
    dna_extract = dna_subparsers.add_parser("extract")
    dna_extract.add_argument("id")
    dna_show = dna_subparsers.add_parser("show")
    dna_show.add_argument("id")
    dna_subparsers.add_parser("list")

    blueprint = subparsers.add_parser("blueprint")
    blueprint_subparsers = blueprint.add_subparsers(dest="subcommand")
    blueprint_generate = blueprint_subparsers.add_parser("generate")
    blueprint_generate.add_argument("id")
    blueprint_show = blueprint_subparsers.add_parser("show")
    blueprint_show.add_argument("id")
    blueprint_subparsers.add_parser("list")

    outline = subparsers.add_parser("outline")
    outline_subparsers = outline.add_subparsers(dest="subcommand")
    outline_generate = outline_subparsers.add_parser("generate")
    outline_generate.add_argument("id")
    outline_generate.add_argument("--llm", action="store_true")
    outline_show = outline_subparsers.add_parser("show")
    outline_show.add_argument("id")

    script = subparsers.add_parser("script")
    script_subparsers = script.add_subparsers(dest="subcommand")
    script_generate = script_subparsers.add_parser("generate")
    script_generate.add_argument("id")
    script_generate.add_argument("--episodes", default="1-3")
    script_generate.add_argument("--llm", action="store_true")
    script_show = script_subparsers.add_parser("show")
    script_show.add_argument("id")
    script_show.add_argument("--episode", type=int, required=True)
    script_evaluate = script_subparsers.add_parser("evaluate")
    script_evaluate.add_argument("id")
    script_evaluation = script_subparsers.add_parser("evaluation")
    script_evaluation_subparsers = script_evaluation.add_subparsers(dest="evaluation_command")
    script_evaluation_show = script_evaluation_subparsers.add_parser("show")
    script_evaluation_show.add_argument("id")

    hot_score = subparsers.add_parser("hot-score")
    hot_score_subparsers = hot_score.add_subparsers(dest="subcommand")
    hot_score_calculate = hot_score_subparsers.add_parser("calculate")
    hot_score_calculate.add_argument("id")

    queue = subparsers.add_parser("research-queue")
    queue_subparsers = queue.add_subparsers(dest="subcommand")
    queue_subparsers.add_parser("list")
    queue_show = queue_subparsers.add_parser("show")
    queue_show.add_argument("id")

    research = subparsers.add_parser("research")
    research_subparsers = research.add_subparsers(dest="subcommand")
    research_run = research_subparsers.add_parser("run")
    research_run.add_argument("candidate_id", nargs="?")
    research_queue = research_subparsers.add_parser("queue")
    research_queue_subparsers = research_queue.add_subparsers(dest="queue_command")
    research_queue_subparsers.add_parser("list")
    research_task = research_subparsers.add_parser("task")
    research_task_subparsers = research_task.add_subparsers(dest="task_command")
    research_task_subparsers.add_parser("create")
    research_task_show = research_task_subparsers.add_parser("show")
    research_task_show.add_argument("id")
    research_task_run = research_task_subparsers.add_parser("run")
    research_task_run.add_argument("id")
    research_candidate = research_subparsers.add_parser("candidate")
    research_candidate_subparsers = research_candidate.add_subparsers(dest="candidate_command")
    research_candidate_show = research_candidate_subparsers.add_parser("show")
    research_candidate_show.add_argument("id")
    research_candidate_subparsers.add_parser("list")
    research_candidate_verify = research_candidate_subparsers.add_parser("verify")
    research_candidate_verify.add_argument("id")
    research_retry = research_subparsers.add_parser("retry")
    research_retry.add_argument("id")
    return parser


async def _dispatch(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.command is None:
        parser.print_help()
        return
    async with AsyncSessionLocal() as session:
        if args.command == "discover":
            await discover_database_backed(
                args.source, args.file, session, args.query, args.limit, debug=args.debug
            )
        elif args.command == "config" and args.subcommand == "show":
            config_show()
        elif args.command == "discovery" and args.subcommand == "reset":
            await discovery_reset(session, yes=args.yes)
        elif args.command == "discovery" and args.subcommand == "audit-queue":
            await discovery_audit_queue(
                session,
                limit=args.limit,
                priority=args.priority,
                as_json=args.json,
            )
        elif args.command == "discovery-run" and args.subcommand == "show":
            await discovery_run_show(session, args.id)
        elif args.command == "discovery-run" and args.subcommand == "candidates":
            await discovery_run_candidates(session, args.id)
        elif args.command == "candidates" and args.subcommand == "list":
            await candidates_list(
                session, priority=args.priority, limit=args.limit, run_id_text=args.run_id
            )
        elif args.command == "candidates" and args.subcommand == "cleanup":
            await candidates_cleanup(session, apply=args.apply)
        elif args.command == "candidate" and args.subcommand == "show":
            await candidate_show(session, args.id)
        elif args.command == "candidate" and args.subcommand == "evaluate":
            await candidate_evaluate(session, args.id)
        elif args.command == "candidate" and args.subcommand == "evaluation":
            if args.evaluation_command == "list":
                await candidate_evaluation_list(session)
            elif args.evaluation_command == "show":
                await candidate_evaluation_show(session, args.id)
            else:
                raise CLIError("unknown or incomplete candidate evaluation command")
        elif args.command == "dna" and args.subcommand == "extract":
            await dna_extract(session, args.id)
        elif args.command == "dna" and args.subcommand == "show":
            await dna_show(session, args.id)
        elif args.command == "dna" and args.subcommand == "list":
            await dna_list(session)
        elif args.command == "blueprint" and args.subcommand == "generate":
            await blueprint_generate(session, args.id)
        elif args.command == "blueprint" and args.subcommand == "show":
            await blueprint_show(session, args.id)
        elif args.command == "blueprint" and args.subcommand == "list":
            await blueprint_list(session)
        elif args.command == "outline" and args.subcommand == "generate":
            await outline_generate(session, args.id, use_llm=args.llm)
        elif args.command == "outline" and args.subcommand == "show":
            await outline_show(session, args.id)
        elif args.command == "script" and args.subcommand == "generate":
            await script_generate(session, args.id, args.episodes, use_llm=args.llm)
        elif args.command == "script" and args.subcommand == "show":
            await script_show(session, args.id, args.episode)
        elif args.command == "script" and args.subcommand == "evaluate":
            await script_evaluate(session, args.id)
        elif args.command == "script" and args.subcommand == "evaluation":
            if args.evaluation_command == "show":
                await script_evaluation_show(session, args.id)
            else:
                raise CLIError("unknown or incomplete script evaluation command")
        elif args.command == "hot-score" and args.subcommand == "calculate":
            await hot_score_calculate(session, args.id)
        elif args.command == "research-queue" and args.subcommand == "list":
            await research_queue_list(session)
        elif args.command == "research-queue" and args.subcommand == "show":
            await research_queue_show(session, args.id)
        elif args.command == "research" and args.subcommand == "queue":
            if args.queue_command == "list":
                await research_queue_list(session)
            else:
                raise CLIError("unknown or incomplete research queue command")
        elif args.command == "research" and args.subcommand == "task":
            if args.task_command == "create":
                await research_task_create(session)
            elif args.task_command == "show":
                await research_task_show(session, args.id)
            elif args.task_command == "run":
                await research_task_run(session, args.id)
            else:
                raise CLIError("unknown or incomplete research task command")
        elif args.command == "research" and args.subcommand == "candidate":
            if args.candidate_command == "show":
                await research_candidate_show(session, args.id)
            elif args.candidate_command == "list":
                await research_candidate_list(session)
            elif args.candidate_command == "verify":
                await research_candidate_verify(session, args.id)
            else:
                raise CLIError("unknown or incomplete research candidate command")
        elif args.command == "research" and args.subcommand == "retry":
            await research_retry(session, args.id)
        elif args.command == "research" and args.subcommand == "run":
            await research_run_command(session, args.candidate_id)
        else:
            raise CLIError("unknown or incomplete command")


async def discover_database_backed(
    source_name: str,
    file_path: Path,
    session: AsyncSession,
    queries: list[str] | None = None,
    limit: int = 20,
    *,
    debug: bool = False,
) -> None:
    """Run discovery and persist results to the database."""

    if source_name == "manual":
        if not file_path.exists():
            raise CLIError(f"manual fixture not found: {file_path}")
        source: DiscoverySource = ManualDiscoverySource.from_json_file(file_path)
    else:
        source = _build_web_source(queries=queries, limit=limit)
    repo = DiscoveryRepository(session)
    result = await DatabaseDiscoveryService(repository=repo).run_source(source)
    await session.commit()
    queue_counts = Counter(item.priority for item in result.queue_items)
    print("Discovery completed.\n")
    print(f"Run ID: {result.run_id}\n")
    non_drama = sum(
        count for result_type, count in result.type_counts.items() if result_type != "DRAMA"
    )
    print(f"Raw results: {result.raw_results}")
    print(f"Extracted drama candidates: {result.candidates_discovered}")
    print(f"Non-drama: {non_drama}")
    print(f"Unique dramas: {result.unique_dramas}")
    print(f"Duplicates merged: {result.duplicates_merged}")
    print(f"Rejected/unknown: {result.type_counts.get('UNKNOWN', 0)}")
    print(f"Low-quality/rejected: {result.low_quality_rejected}\n")
    print("Type counts:")
    for result_type in (
        "DRAMA",
        "ARTICLE",
        "RANKING",
        "PLATFORM",
        "CATEGORY",
        "GENRE",
        "PERSON",
        "DATE_RANGE",
        "NAVIGATION",
        "UNKNOWN",
    ):
        print(f"{result_type}: {result.type_counts.get(result_type, 0)}")
    print()
    print("Top candidates:")
    await _print_top_candidates(repo, result.queue_items)
    print("\nResearch queue:")
    for priority in ("P0", "P1", "P2", "P3"):
        print(f"{priority}: {queue_counts.get(priority, 0)}")


def _build_web_source(queries: list[str] | None, limit: int) -> WebSearchDiscoverySource:
    settings = get_settings()
    query_list = queries or [
        query.strip() for query in settings.web_discovery_queries.split("|") if query.strip()
    ]
    if not query_list:
        raise CLIError("At least one web discovery query is required")
    try:
        provider = create_search_provider(settings)
    except SearchProviderConfigurationError as exc:
        raise CLIError(str(exc)) from exc
    return WebSearchDiscoverySource(
        search_provider=provider,
        queries=query_list,
        limit=limit,
    )


def config_show() -> None:
    """Print safe runtime configuration diagnostics."""

    settings = get_settings()
    backend = settings.database_url.split(":", 1)[0]
    query_count = len([q for q in settings.web_discovery_queries.split("|") if q.strip()])
    print("DATABASE:")
    print(f"  configured: {'yes' if settings.database_url else 'no'}")
    print(f"  backend: {backend}")
    print("\nWEB SEARCH:")
    print(f"  provider: {settings.web_search_provider or '-'}")
    print(f"  endpoint: {effective_search_endpoint(settings)}")
    api_key_status = (
        "configured" if (settings.web_search_api_key or settings.tavily_api_key) else "missing"
    )
    print(f"  api_key: {api_key_status}")
    print("\nDISCOVERY:")
    print(f"  queries: {query_count}")
    print(f"  candidate_quality_min_threshold: {settings.candidate_quality_min_threshold}")


async def discovery_reset(session: AsyncSession, *, yes: bool) -> None:
    """Delete discovery data in development only."""

    settings = get_settings()
    if settings.environment != "development":
        raise CLIError("discovery reset is only allowed when ENVIRONMENT=development")
    if not yes:
        answer = input("WARNING: This will delete all discovery data. Continue? [y/N] ")
        if answer.lower() != "y":
            print("Reset cancelled.")
            return
    counts = await DiscoveryRepository(session).reset_discovery_data()
    await session.commit()
    print("Discovery data reset complete.")
    print(f"deleted candidates: {counts.get('candidates', 0)}")
    print(f"deleted runs: {counts.get('runs', 0)}")
    print(f"deleted observations: {counts.get('observations', 0)}")
    print(f"deleted signals: {counts.get('signals', 0)}")
    print(f"deleted hot_scores: {counts.get('hot_scores', 0)}")
    print(f"deleted queue_items: {counts.get('queue_items', 0)}")


async def discovery_audit_queue(
    session: AsyncSession,
    *,
    limit: int,
    priority: str | None,
    as_json: bool,
) -> None:
    """Audit current research queue evidence semantics."""

    repo = DiscoveryRepository(session)
    bundles: list[QueuedCandidateEvidenceBundle] = []
    for item in await repo.list_queue_items():
        if priority is not None and item.priority != priority:
            continue
        candidate = await repo.get_candidate_by_id(item.drama_id)
        if candidate is None:
            continue
        latest = await repo.get_latest_hot_score(item.drama_id)
        signals = await repo.list_signals(item.drama_id)
        bundles.append(
            QueuedCandidateEvidenceBundle(
                candidate=candidate,
                queue_item=item,
                latest_score=latest,
                signals=signals,
            )
        )
    bundles.sort(
        key=lambda bundle: (
            PRIORITY_ORDER.get(bundle.queue_item.priority, 99),
            -float(bundle.latest_score.hot_score) if bundle.latest_score is not None else 0.0,
            bundle.candidate.normalized_title,
        )
    )
    audit = audit_queue_candidates(bundles[:limit])
    if as_json:
        print(json.dumps(audit.to_dict(), ensure_ascii=False, indent=2))
        return
    _print_discovery_queue_audit(audit)


def _print_discovery_queue_audit(audit: QueueAuditResult) -> None:
    print("DISCOVERY QUEUE EVIDENCE AUDIT")
    print("================================\n")
    print(f"Queue candidates: {len(audit.candidates)}\n")
    _print_counter("Measurement type", audit.measurement_type_counts)
    _print_counter("Extraction method", audit.extraction_method_counts)
    _print_counter("Candidate-specific popularity", audit.popularity_attribution_counts)
    _print_counter("Candidate-specific ranking", audit.ranking_attribution_counts)
    _print_counter("Evidence quality", audit.evidence_quality_counts)
    _print_counter("Independent source count", audit.independent_source_count_buckets)
    print("Queue precision:")
    print(f"  valid: {audit.valid_count}")
    print(f"  invalid: {audit.invalid_count}")
    print(f"  precision: {audit.queue_precision:.2f}%\n")
    print("Leakage checks:")
    print(f"  fake_rank_leakage: {len(audit.fake_rank_leakage)}")
    print(f"  page_level_popularity_leakage: {len(audit.page_level_popularity_leakage)}")
    print(f"  mention_only_candidates: {len(audit.mention_only_candidates)}")
    print(f"  historical_28_02_pattern_rank_cases: {len(audit.historical_2802_cases)}\n")
    for candidate in audit.candidates:
        _print_candidate_audit(candidate.to_dict())


def _print_counter(title: str, counter: Counter[str]) -> None:
    print(f"{title}:")
    if not counter:
        print("  -")
    for key, count in sorted(counter.items()):
        print(f"  {key:<24} {count}")
    print()


def _print_candidate_audit(candidate: dict[str, object]) -> None:
    print("Candidate:")
    print(f"  id: {candidate['candidate_id']}")
    print(f"  title: {candidate['title']}")
    print(f"  hot_score: {candidate['hot_score']}")
    print(f"  priority: {candidate['priority']}")
    measurement = candidate["measurement"]
    popularity = candidate["popularity"]
    ranking = candidate["ranking"]
    sources = candidate["sources"]
    eligibility = candidate["queue_eligibility"]
    if not isinstance(measurement, dict):
        return
    if not isinstance(popularity, dict) or not isinstance(ranking, dict):
        return
    if not isinstance(sources, dict) or not isinstance(eligibility, dict):
        return
    print("\nMeasurement:")
    print(f"  type: {measurement.get('type')}")
    print(f"  extraction_method: {measurement.get('extraction_method')}")
    print(f"  extraction_weight: {measurement.get('extraction_weight')}")
    print("\nPopularity:")
    print(f"  value: {popularity.get('value')}")
    print(f"  attribution: {popularity.get('attribution')}")
    print(f"  reason: {popularity.get('reason')}")
    print("\nRanking:")
    print(f"  rank: {ranking.get('rank')}")
    print(f"  attribution: {ranking.get('attribution')}")
    print(f"  reason: {ranking.get('reason')}")
    print("\nSources:")
    print(f"  source_count: {sources.get('source_count')}")
    print(f"  independent_domains: {sources.get('independent_domains')}")
    print("\nEvidence:")
    evidence = candidate["evidence"]
    if isinstance(evidence, list):
        for item in evidence:
            if not isinstance(item, dict):
                continue
            print(f"  - source: {item.get('source')}")
            print(f"    url: {item.get('url')}")
            print(f"    source_title: {item.get('source_title')}")
            print(f"    extraction_method: {item.get('extraction_method')}")
            print(f"    measurement_type: {item.get('measurement_type')}")
            print(f"    popularity: {item.get('popularity')}")
            print(f"    rank: {item.get('rank')}")
    print("\nQUEUE ELIGIBILITY:")
    print(f"  {eligibility.get('status')}")
    print("\nREASON:")
    print(f"  {eligibility.get('reason')}")
    print("--------------------------------")


async def discovery_run_show(session: AsyncSession, run_id_text: str) -> None:
    """Show one discovery run and qualification counts."""

    run_id = _parse_uuid(run_id_text, "discovery run")
    repo = DiscoveryRepository(session)
    run = await repo.get_run_by_id(run_id)
    if run is None:
        raise CLIError(f"discovery run not found: {run_id}")
    observations = await repo.list_search_observations(run_id)
    type_counts = Counter(observation.result_type for observation in observations)
    candidates = await repo.list_candidates_for_run(run_id)
    print("Discovery Run")
    print("--------------------------------")
    print(f"ID: {run.id}")
    print(f"Source: {run.source}")
    print(f"Started at: {run.started_at}")
    print(f"Completed at: {run.completed_at or '-'}")
    print(f"Candidate count: {run.candidate_count}")
    print(f"Error count: {run.error_count}")
    print(f"Raw observations: {len(observations)}")
    print(f"Run candidates: {len(candidates)}")
    print("Type counts:")
    for result_type, count in sorted(type_counts.items()):
        print(f"  {result_type}: {count}")


async def discovery_run_candidates(session: AsyncSession, run_id_text: str) -> None:
    """List candidates produced in one discovery run."""

    run_id = _parse_uuid(run_id_text, "discovery run")
    repo = DiscoveryRepository(session)
    run = await repo.get_run_by_id(run_id)
    if run is None:
        raise CLIError(f"discovery run not found: {run_id}")
    candidates = await repo.list_candidates_for_run(run_id)
    print("Discovery Run Candidates")
    print("--------------------------------")
    for candidate in candidates:
        latest = await repo.get_latest_hot_score(candidate.id)
        print(
            f"{candidate.id}  {candidate.normalized_title}  "
            f"quality={candidate.candidate_quality or '-'}  score={_score_text(latest)}"
        )


async def candidates_cleanup(session: AsyncSession, *, apply: bool) -> None:
    """Dry-run or remove invalid/low-quality discovery candidates in development."""

    settings = get_settings()
    if apply and settings.environment != "development":
        raise CLIError("candidate cleanup --apply is only allowed when ENVIRONMENT=development")
    repo = DiscoveryRepository(session)
    scorer = CandidateQualityScorer()
    candidates = await repo.list_candidates(limit=None)
    invalid: list[DramaCandidateRecord] = []
    duplicates: list[DramaCandidateRecord] = []
    seen: set[str] = set()
    for candidate in candidates:
        title = candidate.canonical_title or candidate.normalized_title
        quality = float(candidate.candidate_quality or 0)
        recomputed = scorer.score(
            raw_title=candidate.raw_title or candidate.title,
            candidate_title=title,
            source_url=candidate.source_url,
        )
        is_invalid = quality < settings.candidate_quality_min_threshold or recomputed.score < 35
        if title in seen:
            duplicates.append(candidate)
        else:
            seen.add(title)
        if is_invalid:
            invalid.append(candidate)
    to_remove = list({candidate.id: candidate for candidate in [*invalid, *duplicates]}.values())
    print("Candidate cleanup")
    print("--------------------------------")
    print(f"Invalid candidates: {len(invalid)}")
    print(f"Duplicate candidates: {len(duplicates)}")
    print(f"Candidates to remove: {len(to_remove)}")
    if not apply:
        print("Dry run only. Use --apply to delete in development.")
        return
    for candidate in to_remove:
        await session.delete(candidate)
    await session.commit()
    print("Cleanup applied.")


async def candidates_list(
    session: AsyncSession, priority: str | None, limit: int, run_id_text: str | None = None
) -> None:
    """List candidates from the database."""

    repo = DiscoveryRepository(session)
    if run_id_text is not None:
        candidates = await repo.list_candidates_for_run(_parse_uuid(run_id_text, "discovery run"))
    else:
        candidates = await repo.list_candidates(limit=None)
    rows = []
    for candidate in candidates:
        latest = await repo.get_latest_hot_score(candidate.id)
        queue_item = await repo.get_queue_item_by_drama_id(candidate.id)
        if priority is not None and (queue_item is None or queue_item.priority != priority):
            continue
        rows.append((candidate, latest, queue_item))
    rows.sort(key=lambda row: float(row[1].hot_score) if row[1] is not None else -1, reverse=True)
    rows = rows[:limit]
    print("Candidates:\n")
    print("ID                                  Title                 Score    Priority  Status")
    print(
        "----------------------------------------------------------------------------------------"
    )
    for candidate, latest, queue_item in rows:
        score = _score_text(latest)
        item_priority = queue_item.priority if queue_item is not None else "-"
        print(
            f"{candidate.id}  {candidate.normalized_title:<20}  "
            f"{score:<7}  {item_priority:<8}  {_score_status_text(latest)}"
        )


async def candidate_show(session: AsyncSession, candidate_id_text: str) -> None:
    """Show one candidate from the database."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    repo = DiscoveryRepository(session)
    candidate = await repo.get_candidate_by_id(candidate_id)
    if candidate is None:
        raise CLIError(f"candidate not found: {candidate_id}")
    signals = await repo.list_signals(candidate.id)
    latest = await repo.get_latest_hot_score(candidate.id)
    queue_item = await repo.get_queue_item_by_drama_id(candidate.id)
    print("Candidate")
    print("--------------------------------")
    print(f"ID: {candidate.id}")
    print(f"Title: {candidate.normalized_title}")
    print(f"Canonical title: {candidate.canonical_title or candidate.normalized_title}")
    print(f"Raw title: {candidate.raw_title or '-'}")
    print(f"Quality: {candidate.candidate_quality or '-'}")
    print(f"Genre: {candidate.genre or '-'}")
    print(f"Created at: {candidate.created_at}")
    print(f"Updated at: {candidate.updated_at}")
    print("\nSource signals:")
    for signal in signals:
        print(f"- source: {signal.source}")
        print(f"  url: {signal.source_url}")
        print(f"  rank: {signal.rank}")
        print(f"  views: {signal.views}")
        print(f"  likes: {signal.likes}")
        print(f"  comments: {signal.comments}")
        print(f"  discovery_query: {signal.discovery_query or '-'}")
        print(f"  snippet: {signal.snippet or '-'}")
        print(f"  evidence_score: {signal.evidence_score or '-'}")
        print(f"  extraction_method: {signal.extraction_method or '-'}")
        print(f"  extraction_weight: {signal.extraction_weight or '-'}")
        print(f"  measurement_type: {signal.measurement_type}")
        print("  Popularity attribution:")
        print(f"    value: {signal.popularity_value or '-'}")
        print(f"    attribution: {signal.popularity_attribution or '-'}")
        print(f"    reason: {signal.popularity_reason or '-'}")
        print(f"  observed_at: {signal.observed_at}")
    print("\nLatest HotScore:")
    print(_score_text(latest))
    print(f"Score status: {_score_status_text(latest)}")
    print("\nResearch status:")
    print(queue_item.status if queue_item is not None else "-")
    print("Priority:")
    print(queue_item.priority if queue_item is not None else "-")


async def candidate_evaluate(session: AsyncSession, candidate_id_text: str) -> None:
    """Evaluate one researched candidate."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    service = CandidateEvaluationService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
    )
    try:
        evaluation = await service.evaluate(candidate_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Candidate evaluated.")
    print(f"Candidate ID: {evaluation.candidate_id}")
    print(f"Status: {evaluation.candidate_status.value}")
    print(f"Evaluation score: {evaluation.evaluation_score:.2f}")
    print(f"Confidence: {evaluation.confidence}")
    print(f"Recommendation: {evaluation.recommendation}")
    print(f"Reason: {evaluation.reason}")
    print(f"Supporting evidence IDs: {[str(item) for item in evaluation.supporting_evidence_ids]}")


async def candidate_evaluation_list(session: AsyncSession) -> None:
    """List latest candidate evaluations."""

    evaluation_repo = CandidateEvaluationRepository(session)
    research_repo = ResearchRepository(session)
    rows = await evaluation_repo.list_latest()
    print("Candidate Evaluations")
    print("--------------------------------")
    header_prefix = "Candidate ID                          Title"
    header = f"{header_prefix:<58}Score   Status    Confidence"
    print(header)
    for record in rows:
        candidate = await research_repo.get_candidate(record.candidate_id)
        title = candidate.normalized_title if candidate is not None else "-"
        print(
            f"{record.candidate_id}  {title:<20}  "
            f"{float(record.evaluation_score):<6.2f}  {record.candidate_status:<8}  "
            f"{record.confidence}"
        )


async def candidate_evaluation_show(session: AsyncSession, candidate_id_text: str) -> None:
    """Show latest candidate evaluation for one candidate."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CandidateEvaluationRepository(session).get_latest(candidate_id)
    if record is None:
        raise CLIError(f"candidate evaluation not found: {candidate_id}")
    candidate = await ResearchRepository(session).get_candidate(candidate_id)
    print("Candidate Evaluation")
    print("--------------------------------")
    print(f"Candidate ID: {record.candidate_id}")
    print(f"Title: {candidate.normalized_title if candidate is not None else '-'}")
    print(f"Status: {record.candidate_status}")
    print(f"Evaluation score: {float(record.evaluation_score):.2f}")
    print(f"Confidence: {record.confidence}")
    print(f"Recommendation: {record.recommendation}")
    print(f"Reason: {record.reason}")
    print(f"Algorithm: {record.algorithm_version}")
    print("Supporting evidence IDs:")
    raw_evidence_ids = record.supporting_evidence_ids
    evidence_ids = raw_evidence_ids if isinstance(raw_evidence_ids, list) else []
    if not evidence_ids:
        print("  -")
    for evidence_id in evidence_ids:
        print(f"  {evidence_id}")
    print("Score breakdown:")
    breakdown = record.score_breakdown if isinstance(record.score_breakdown, dict) else {}
    for key, value in breakdown.items():
        print(f"  {key}: {value}")
    print("Risk flags:")
    risk_flags = record.risk_flags if isinstance(record.risk_flags, list) else []
    if not risk_flags:
        print("  -")
    for flag in risk_flags:
        print(f"  {flag}")


async def dna_extract(session: AsyncSession, candidate_id_text: str) -> None:
    """Extract Drama DNA for an evaluated candidate."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    service = CandidateDNAService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
    )
    try:
        dna = await service.extract(candidate_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Drama DNA extracted.")
    print(f"Candidate ID: {dna.candidate_id}")
    print(f"Evaluation ID: {dna.evaluation_id}")
    print(f"Candidate status: {dna.candidate_status}")
    print(f"Overall confidence: {dna.overall_confidence}")
    print(f"Supporting evidence IDs: {[str(item) for item in dna.supporting_evidence_ids]}")
    print("Fields:")
    for name, field in dna.fields.items():
        print(f"  {name}: {field.value or '-'}")
        print(f"    confidence: {field.confidence}")
        print(f"    evidence_ids: {[str(item) for item in field.supporting_evidence_ids]}")


async def dna_show(session: AsyncSession, candidate_id_text: str) -> None:
    """Show latest Drama DNA for a candidate."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CandidateDNARepository(session).get_latest(candidate_id)
    if record is None:
        raise CLIError(f"candidate DNA not found: {candidate_id}")
    candidate = await ResearchRepository(session).get_candidate(candidate_id)
    print("Candidate Drama DNA")
    print("--------------------------------")
    print(f"Candidate ID: {record.candidate_id}")
    print(f"Title: {candidate.normalized_title if candidate is not None else '-'}")
    print(f"Candidate status: {record.candidate_status}")
    print(f"Overall confidence: {record.overall_confidence}")
    print(f"Algorithm: {record.algorithm_version}")
    print("Fields:")
    fields = record.dna_fields if isinstance(record.dna_fields, dict) else {}
    for name, field in fields.items():
        if not isinstance(field, dict):
            continue
        print(f"  {name}: {field.get('value') or '-'}")
        print(f"    confidence: {field.get('confidence')}")
        print(f"    evidence_ids: {field.get('supporting_evidence_ids')}")


async def dna_list(session: AsyncSession) -> None:
    """List latest candidate Drama DNA extractions."""

    repo = CandidateDNARepository(session)
    research_repo = ResearchRepository(session)
    rows = await repo.list_latest()
    print("Candidate Drama DNA")
    print("--------------------------------")
    header_prefix = "Candidate ID                          Title"
    print(f"{header_prefix:<58}Status    Confidence")
    for record in rows:
        candidate = await research_repo.get_candidate(record.candidate_id)
        title = candidate.normalized_title if candidate is not None else "-"
        print(
            f"{record.candidate_id}  {title:<20}  "
            f"{record.candidate_status:<8}  {record.overall_confidence}"
        )


def _creation_service(session: AsyncSession, *, use_llm: bool = False) -> CreationPipelineService:
    settings = get_settings()
    model = settings.default_model or settings.llm_standard_model
    llm_client: LLMClient | None = None
    if use_llm and model:
        if settings.llm_provider == "deepseek" and settings.deepseek_api_key is not None:
            llm_client = DeepSeekChatLLMClient(settings=settings)
        elif settings.llm_provider == "openai" and settings.openai_api_key is not None:
            llm_client = OpenAIResponsesLLMClient(settings=settings)
    return CreationPipelineService(
        research_repository=ResearchRepository(session),
        evaluation_repository=CandidateEvaluationRepository(session),
        dna_repository=CandidateDNARepository(session),
        creation_repository=CreationPipelineRepository(session),
        llm_client=llm_client,
        llm_model=model if use_llm else None,
    )


async def blueprint_generate(session: AsyncSession, candidate_id_text: str) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    try:
        record = await _creation_service(session).generate_blueprint(candidate_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Story Blueprint generated.")
    _print_blueprint(record)


async def blueprint_show(session: AsyncSession, candidate_id_text: str) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CreationPipelineRepository(session).get_blueprint(candidate_id)
    if record is None:
        raise CLIError(f"blueprint not found: {candidate_id}")
    _print_blueprint(record)


async def blueprint_list(session: AsyncSession) -> None:
    repo = CreationPipelineRepository(session)
    research = ResearchRepository(session)
    print("Story Blueprints")
    print("--------------------------------")
    for record in await repo.list_blueprints():
        candidate = await research.get_candidate(record.candidate_id)
        print(f"{record.candidate_id}  {candidate.normalized_title if candidate else '-'}")


def _print_blueprint(record: Any) -> None:
    print("Story Blueprint")
    print("--------------------------------")
    print(f"Candidate ID: {record.candidate_id}")
    payload = record.blueprint if isinstance(record.blueprint, dict) else {}
    for key, item in payload.items():
        if isinstance(item, dict):
            print(f"{key} [{item.get('source_type')}]: {item.get('value')}")
            print(f"  evidence_ids: {item.get('evidence_ids')}")


async def outline_generate(
    session: AsyncSession, candidate_id_text: str, *, use_llm: bool = False
) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    try:
        service = _creation_service(session, use_llm=use_llm)
        record = await service.generate_outline(candidate_id, use_llm=use_llm)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Episode Outline generated.")
    print(f"LLM requested: {use_llm}")
    print(f"LLM used: {record.algorithm_version.startswith('llm-')}")
    if service.last_llm_metadata:
        print(f"LLM metadata: {service.last_llm_metadata}")
    _print_outline(record)


async def outline_show(session: AsyncSession, candidate_id_text: str) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CreationPipelineRepository(session).get_outline(candidate_id)
    if record is None:
        raise CLIError(f"outline not found: {candidate_id}")
    _print_outline(record)


def _print_outline(record: Any) -> None:
    print("Episode Outline")
    print("--------------------------------")
    print(f"Candidate ID: {record.candidate_id}")
    episodes = record.episodes if isinstance(record.episodes, list) else []
    for episode in episodes:
        if not isinstance(episode, dict):
            continue
        print(f"Episode {episode.get('episode_number')}")
        for key in ("hook", "conflict", "escalation", "turning_point", "cliffhanger"):
            print(f"  {key}: {episode.get(key)}")
        print(f"  involved_characters: {episode.get('involved_characters')}")


async def script_generate(
    session: AsyncSession, candidate_id_text: str, episodes: str, *, use_llm: bool = False
) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    try:
        service = _creation_service(session, use_llm=use_llm)
        records = await service.generate_scripts(
            candidate_id, parse_episode_range(episodes), use_llm=use_llm
        )
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Scripts generated.")
    print(f"LLM requested: {use_llm}")
    print(f"LLM used: {any(record.algorithm_version.startswith('llm-') for record in records)}")
    if service.last_llm_metadata:
        print(f"LLM metadata: {service.last_llm_metadata}")
    for record in records:
        print(f"Episode {record.episode_number}: {record.title}")


async def script_show(session: AsyncSession, candidate_id_text: str, episode: int) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CreationPipelineRepository(session).get_script(candidate_id, episode)
    if record is None:
        raise CLIError(f"script not found for episode {episode}: {candidate_id}")
    print(record.script)


async def script_evaluate(session: AsyncSession, candidate_id_text: str) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    try:
        record = await _creation_service(session).evaluate_scripts(candidate_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    _print_script_evaluation(record)


async def script_evaluation_show(session: AsyncSession, candidate_id_text: str) -> None:
    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    record = await CreationPipelineRepository(session).get_script_evaluation(candidate_id)
    if record is None:
        raise CLIError(f"script evaluation not found: {candidate_id}")
    _print_script_evaluation(record)


def _print_script_evaluation(record: Any) -> None:
    print("Script Evaluation")
    print("--------------------------------")
    print(f"Candidate ID: {record.candidate_id}")
    print(f"Overall score: {float(record.overall_score):.2f}")
    print(f"Status: {record.status}")
    print("Score breakdown:")
    breakdown = record.score_breakdown if isinstance(record.score_breakdown, dict) else {}
    for key, value in breakdown.items():
        print(f"  {key}: {value}")
    print(f"Risk flags: {record.risk_flags}")
    print(f"Problems: {record.problems}")
    print(f"Recommendations: {record.recommendations}")


async def hot_score_calculate(session: AsyncSession, candidate_id_text: str) -> None:
    """Recalculate and persist a new hot score."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    repo = DiscoveryRepository(session)
    candidate = await repo.get_candidate_by_id(candidate_id)
    if candidate is None:
        raise CLIError(f"candidate not found: {candidate_id}")
    try:
        previous, new_score, queue_item = await DatabaseDiscoveryService(
            repository=repo
        ).recalculate_hot_score(candidate)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("HotScore recalculated.\n")
    print(f"Drama: {candidate.id}")
    print(f"Title: {candidate.normalized_title}")
    print(f"Previous: {_score_text(previous)}")
    print(f"New: {_score_text(new_score)}")
    print(f"Priority: {queue_item.priority}")


async def research_queue_list(session: AsyncSession) -> None:
    """List research queue items from the database."""

    repo = DiscoveryRepository(session)
    rows: list[
        tuple[DramaResearchQueueItemRecord, DramaCandidateRecord | None, DramaHotScoreRecord | None]
    ] = []
    for item in await repo.list_queue_items():
        candidate = await repo.get_candidate_by_id(item.drama_id)
        latest = await repo.get_latest_hot_score(item.drama_id)
        rows.append((item, candidate, latest))
    rows.sort(
        key=lambda row: (
            PRIORITY_ORDER.get(row[0].priority, 99),
            -(float(row[2].hot_score) if row[2] is not None else -1),
            row[0].created_at,
        )
    )
    grouped: dict[
        str,
        list[
            tuple[
                DramaResearchQueueItemRecord,
                DramaCandidateRecord | None,
                DramaHotScoreRecord | None,
            ]
        ],
    ] = defaultdict(list)
    for row in rows:
        grouped[row[0].priority].append(row)
    print("Research Queue")
    for priority in ("P0", "P1", "P2", "P3"):
        print(f"\n{priority}")
        print("--------------------------------")
        for item, candidate, latest in grouped.get(priority, []):
            title = candidate.normalized_title if candidate is not None else "-"
            print(
                f"{item.id}   {title}   {_score_text(latest)}   "
                f"{_score_status_text(latest)}   {item.status}"
            )


async def research_queue_show(session: AsyncSession, queue_id_text: str) -> None:
    """Show one research queue item."""

    queue_id = _parse_uuid(queue_id_text, "queue item")
    repo = DiscoveryRepository(session)
    item = await repo.get_queue_item_by_id(queue_id)
    if item is None:
        raise CLIError(f"queue item not found: {queue_id}")
    candidate = await repo.get_candidate_by_id(item.drama_id)
    latest = await repo.get_latest_hot_score(item.drama_id)
    print("Research Queue Item")
    print("--------------------------------")
    print(f"Queue ID: {item.id}")
    print(f"Drama ID: {item.drama_id}")
    print(f"Title: {candidate.normalized_title if candidate is not None else '-'}")
    print(f"Priority: {item.priority}")
    print(f"Status: {item.status}")
    print(f"Reason: {item.reason}")
    print(f"HotScore: {_score_text(latest)}")
    print(f"Score status: {_score_status_text(latest)}")
    print(f"Created at: {item.created_at}")
    print(f"Started at: {item.started_at or '-'}")
    print(f"Completed at: {item.completed_at or '-'}")


async def research_task_show(session: AsyncSession, task_id_text: str) -> None:
    """Show one research task."""

    task_id = _parse_uuid(task_id_text, "research task")
    repo = ResearchRepository(session)
    task = await repo.get_task(task_id)
    if task is None:
        raise CLIError(f"research task not found: {task_id}")
    candidate = await repo.get_candidate(task.candidate_id)
    evidence = await repo.list_evidence_for_task(task.id)
    print("Research Task")
    print("--------------------------------")
    print(f"Task ID: {task.id}")
    print(f"Candidate ID: {task.candidate_id}")
    print(f"Title: {candidate.normalized_title if candidate is not None else '-'}")
    print(f"Priority: {task.priority}")
    print(f"Status: {task.status}")
    print(f"Attempts: {task.attempt_count}")
    print(f"Evidence count: {len(evidence)}")
    print(f"Last error: {task.last_error or '-'}")
    print(f"Created at: {task.created_at}")
    print(f"Started at: {task.started_at or '-'}")
    print(f"Completed at: {task.completed_at or '-'}")


async def research_task_create(session: AsyncSession) -> None:
    """Create idempotent research tasks from the discovery research queue."""

    tasks = await ResearchService(repository=ResearchRepository(session)).create_tasks_from_queue()
    await session.commit()
    pending = sum(1 for task in tasks if task.status in {"PENDING", "RETRYING", "FAILED"})
    print("Research tasks synchronized from queue.")
    print(f"Tasks: {len(tasks)}")
    print(f"Runnable: {pending}")
    for task in tasks[:20]:
        print(
            f"- {task.id} candidate={task.candidate_id} "
            f"priority={task.priority} status={task.status}"
        )


async def research_task_run(session: AsyncSession, task_id_text: str) -> None:
    """Run one research task using the configured search provider."""

    task_id = _parse_uuid(task_id_text, "research task")
    try:
        provider = create_search_provider(get_settings())
    except SearchProviderConfigurationError as exc:
        raise CLIError(str(exc)) from exc
    try:
        result = await ResearchService(
            repository=ResearchRepository(session), search_provider=provider
        ).run_task(task_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Research task completed.")
    print(f"Task ID: {result.task.id}")
    print(f"Candidate ID: {result.task.candidate_id}")
    print(f"Evidence collected: {len(result.evidence)}")
    print(f"Research status: {result.profile.research_status}")
    print(f"Research confidence: {result.profile.research_confidence}")
    print(f"Research score: {_decimal_text(result.profile.research_score)}")


async def research_run_command(session: AsyncSession, candidate_id_text: str | None) -> None:
    """Convenience command: create/run research for a candidate or next queued task."""

    service = ResearchService(
        repository=ResearchRepository(session),
        search_provider=create_search_provider(get_settings()),
    )
    if candidate_id_text is not None:
        task = await service.create_task_for_candidate(_parse_uuid(candidate_id_text, "candidate"))
    else:
        tasks = await service.create_tasks_from_queue()
        runnable = [task for task in tasks if task.status in {"PENDING", "RETRYING"}]
        if not runnable:
            raise CLIError("no runnable research tasks found")
        task = runnable[0]
    result = await service.run_task(task.id)
    await session.commit()
    print("Research run completed.")
    print(f"Task ID: {result.task.id}")
    print(f"Candidate ID: {result.task.candidate_id}")
    print(f"Evidence collected: {len(result.evidence)}")
    print(f"Research status: {result.profile.research_status}")
    print(f"Research confidence: {result.profile.research_confidence}")
    print(f"Research score: {_decimal_text(result.profile.research_score)}")


async def research_candidate_list(session: AsyncSession) -> None:
    """List researched candidates."""

    repo = ResearchRepository(session)
    profiles = await repo.list_profiles()
    print("Research Candidates")
    print("--------------------------------")
    print(
        "Candidate ID                          Title                 "
        "Score   Confidence          Status"
    )
    for profile in profiles:
        print(
            f"{profile.candidate_id}  {profile.canonical_title:<20}  "
            f"{_decimal_text(profile.research_score):<6}  "
            f"{profile.research_confidence:<18}  {profile.research_status}"
        )


async def research_candidate_show(session: AsyncSession, candidate_id_text: str) -> None:
    """Show research profile, evidence, conflicts, and score for one candidate."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    repo = ResearchRepository(session)
    candidate = await repo.get_candidate(candidate_id)
    if candidate is None:
        raise CLIError(f"candidate not found: {candidate_id}")
    profile = await repo.get_profile(candidate_id)
    evidence = await repo.list_evidence(candidate_id)
    task = await repo.get_task_by_candidate(candidate_id)
    print("Research Candidate")
    print("--------------------------------")
    print(f"Candidate ID: {candidate.id}")
    print(f"Title: {candidate.normalized_title}")
    print(f"Canonical title: {candidate.canonical_title or candidate.normalized_title}")
    print(f"Task ID: {task.id if task is not None else '-'}")
    print(f"Task status: {task.status if task is not None else '-'}")
    if profile is None:
        print("Research profile: -")
    else:
        print("\nProfile")
        print(f"  platform: {profile.platform or '-'}")
        print(f"  release_date: {profile.release_date or '-'}")
        print(f"  episode_count: {profile.episode_count or '-'}")
        print(f"  genre: {profile.genre or '-'}")
        print(f"  status: {profile.research_status}")
        print(f"  confidence: {profile.research_confidence}")
        print(f"  score: {_decimal_text(profile.research_score)}")
        print("\nResearchScore")
        print("----------------------------")
        breakdown = profile.score_breakdown if isinstance(profile.score_breakdown, dict) else {}
        _print_score_breakdown(breakdown)
        print("  popularity:")
        popularity = profile.popularity if isinstance(profile.popularity, dict) else {}
        for key, value in popularity.items():
            print(f"    {key}: {value}")
        print("  field_evidence_ids:")
        field_evidence_ids = (
            profile.field_evidence_ids if isinstance(profile.field_evidence_ids, dict) else {}
        )
        if not field_evidence_ids:
            print("    -")
        for field, evidence_ids in field_evidence_ids.items():
            print(f"    {field}: {evidence_ids}")
        print("  conflicts:")
        conflicts = profile.conflicts if isinstance(profile.conflicts, list) else []
        if not conflicts:
            print("    -")
        for conflict in conflicts:
            print(f"    {conflict}")
    print("\nEvidence")
    for item in evidence:
        _print_research_evidence(item)


async def research_candidate_verify(session: AsyncSession, candidate_id_text: str) -> None:
    """Rebuild a research profile from existing evidence."""

    candidate_id = _parse_uuid(candidate_id_text, "candidate")
    try:
        profile = await ResearchService(repository=ResearchRepository(session)).verify_candidate(
            candidate_id
        )
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Research candidate verified.")
    print(f"Candidate ID: {profile.candidate_id}")
    print(f"Research status: {profile.research_status}")
    print(f"Research confidence: {profile.research_confidence}")
    print(f"Research score: {_decimal_text(profile.research_score)}")


async def research_retry(session: AsyncSession, task_id_text: str) -> None:
    """Retry a failed research task."""

    task_id = _parse_uuid(task_id_text, "research task")
    try:
        task = await ResearchService(repository=ResearchRepository(session)).retry_task(task_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    await session.commit()
    print("Research task marked for retry.")
    print(f"Task ID: {task.id}")
    print(f"Status: {task.status}")


def _print_research_evidence(item: ResearchEvidenceRecord) -> None:
    print(f"- evidence_id: {item.id}")
    print(f"  field: {item.field}")
    print(f"  value: {item.value}")
    print(f"  source: {item.source}")
    print(f"  source_type: {item.source_type}")
    print(f"  source_title: {item.source_title or '-'}")
    print(f"  source_url: {item.source_url}")
    print(f"  evidence_type: {item.evidence_type}")
    print(f"  extraction_method: {item.extraction_method}")
    print(f"  confidence: {item.confidence}")
    metadata = item.raw_metadata if isinstance(item.raw_metadata, dict) else {}
    print(f"  provider: {metadata.get('provider', item.source)}")
    print(f"  query: {metadata.get('query', '-')}")
    print(f"  collected_at: {item.collected_at}")


def _print_score_breakdown(breakdown: dict[str, Any]) -> None:
    labels = {
        "popularity": "Popularity",
        "popularity_growth": "Popularity Growth",
        "cross_source_confirmation": "Cross Source",
        "freshness": "Freshness",
        "platform_evidence": "Platform Evidence",
        "content_completeness": "Content Completeness",
        "evidence_confidence": "Evidence Confidence",
        "final": "Final",
    }
    if not breakdown:
        print("  -")
        return
    for key, label in labels.items():
        if key not in breakdown:
            continue
        print(f"{label}:")
        value = breakdown[key]
        if isinstance(value, dict):
            for sub_key, sub_value in value.items():
                print(f"  {sub_key}: {sub_value}")
        else:
            print(f"  score: {value}")


async def _print_top_candidates(
    repo: DiscoveryRepository, queue_items: Sequence[DramaResearchQueueItemRecord]
) -> None:
    rows: list[
        tuple[DramaResearchQueueItemRecord, DramaCandidateRecord | None, DramaHotScoreRecord | None]
    ] = []
    for item in queue_items:
        latest = await repo.get_latest_hot_score(item.drama_id)
        candidate = await repo.get_candidate_by_id(item.drama_id)
        rows.append((item, candidate, latest))
    rows.sort(key=lambda row: float(row[2].hot_score) if row[2] is not None else -1, reverse=True)
    for index, (item, candidate, latest) in enumerate(rows[:3], start=1):
        title = candidate.normalized_title if candidate is not None else "-"
        print(
            f"{index}. {title}    HotScore {_score_text(latest)}    "
            f"{item.priority}    {_score_status_text(latest)}"
        )


async def _print_discovery_debug(repo: DiscoveryRepository, run_id: UUID) -> None:
    observations = await repo.list_search_observations(run_id)
    print("\nDebug observations:")
    for observation in observations[:50]:
        marker = "ACCEPT" if observation.result_type == "DRAMA" else "REJECT"
        print(f"[{marker}] title={observation.result_title}")
        print(f"  classification={observation.result_type}")
        print(f"  extracted_title={observation.extracted_title or '-'}")
        print(f"  method={observation.extraction_method or '-'}")
        print(f"  reason={observation.rejection_reason or '-'}")
        print(f"  query={observation.query}")


def _score_text(score: Any | None) -> str:
    if score is None:
        return "-"
    return f"{float(score.hot_score):.2f}"


def _score_status_text(score: Any | None) -> str:
    if score is None:
        return "-"
    return str(getattr(score, "score_status", "-"))


def _decimal_text(value: Any | None) -> str:
    if value is None:
        return "-"
    return f"{float(value):.2f}"


def _parse_uuid(value: str, label: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise CLIError(f"invalid {label} UUID: {value}") from exc


if __name__ == "__main__":
    main()

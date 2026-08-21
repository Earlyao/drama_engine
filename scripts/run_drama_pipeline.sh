#!/usr/bin/env bash
set -euo pipefail

# Drama Engine 一键使用脚本
#
# 默认行为：
#   1. 使用当前本地 PostgreSQL 数据库
#   2. 不清库、不 reset、不删除数据
#   3. 自动选择一个候选，跑 Research -> Evaluation -> DNA -> Blueprint -> Outline -> Script -> Script Evaluation
#   4. 打印可人工审阅的蓝图、大纲、前三集剧本和脚本评估
#
# 常用示例：
#   bash scripts/run_drama_pipeline.sh
#   USE_LLM=1 bash scripts/run_drama_pipeline.sh
#   CANDIDATE_ID=<uuid> USE_LLM=1 bash scripts/run_drama_pipeline.sh
#   RUN_DISCOVERY=1 bash scripts/run_drama_pipeline.sh
#
# 可选环境变量：
#   CANDIDATE_ID=<uuid>      指定候选；不填则自动选择 READY 候选，否则选 Research Queue 中 HotScore 最高候选
#   USE_LLM=1               Outline / Script 生成时使用已配置 LLM；未配置则代码会 fallback
#   RUN_DISCOVERY=1          先跑一次真实 Tavily discovery；默认不跑，避免额外 API 消耗
#   DISCOVERY_LIMIT=20       discovery 每个 query 的结果数
#   EPISODES=1-3             生成剧本集数，默认 1-3
#   *_TIMEOUT_SECONDS         覆盖各阶段超时，例如 OUTLINE_TIMEOUT_SECONDS=600

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PYTHON="${PYTHON:-.venv/bin/python}"
ALEMBIC="${ALEMBIC:-.venv/bin/alembic}"
EPISODES="${EPISODES:-1-3}"
USE_LLM="${USE_LLM:-0}"
if [[ "$USE_LLM" == "1" ]]; then
  export LLM_REQUEST_TIMEOUT_SECONDS="${LLM_REQUEST_TIMEOUT_SECONDS:-240}"
  export LLM_MAX_RETRIES="${LLM_MAX_RETRIES:-0}"
fi
RUN_DISCOVERY="${RUN_DISCOVERY:-0}"
DISCOVERY_LIMIT="${DISCOVERY_LIMIT:-20}"

# 命令级 timeout。macOS 默认没有 GNU timeout，所以这里用 Python subprocess timeout。
# DeepSeek 生成 10 集大纲经常需要 70-180 秒，因此 LLM 场景默认给更长时间。
DB_TIMEOUT_SECONDS="${DB_TIMEOUT_SECONDS:-120}"
DISCOVERY_TIMEOUT_SECONDS="${DISCOVERY_TIMEOUT_SECONDS:-360}"
AUDIT_TIMEOUT_SECONDS="${AUDIT_TIMEOUT_SECONDS:-120}"
RESEARCH_TIMEOUT_SECONDS="${RESEARCH_TIMEOUT_SECONDS:-420}"
EVALUATION_TIMEOUT_SECONDS="${EVALUATION_TIMEOUT_SECONDS:-120}"
DNA_TIMEOUT_SECONDS="${DNA_TIMEOUT_SECONDS:-120}"
BLUEPRINT_TIMEOUT_SECONDS="${BLUEPRINT_TIMEOUT_SECONDS:-180}"
OUTLINE_TIMEOUT_SECONDS="${OUTLINE_TIMEOUT_SECONDS:-600}"
SCRIPT_GENERATION_TIMEOUT_SECONDS="${SCRIPT_GENERATION_TIMEOUT_SECONDS:-600}"
SCRIPT_EVALUATION_TIMEOUT_SECONDS="${SCRIPT_EVALUATION_TIMEOUT_SECONDS:-180}"
SHOW_OUTPUT_TIMEOUT_SECONDS="${SHOW_OUTPUT_TIMEOUT_SECONDS:-120}"
INTEGRITY_TIMEOUT_SECONDS="${INTEGRITY_TIMEOUT_SECONDS:-120}"

export PYTHONPATH="${PYTHONPATH:-src}"

if [[ ! -x "$PYTHON" ]]; then
  echo "ERROR: 找不到 $PYTHON。请先创建虚拟环境并安装依赖：python -m pip install '.[dev]'" >&2
  exit 1
fi

run() {
  echo
  echo ">>> $*"
  "$@"
}

run_timed() {
  local seconds="$1"
  shift
  echo
  echo ">>> [timeout ${seconds}s] $*"
  "$PYTHON" - "$seconds" "$@" <<'PY'
import subprocess
import sys

seconds = int(sys.argv[1])
cmd = sys.argv[2:]
try:
    raise SystemExit(subprocess.run(cmd, timeout=seconds).returncode)
except subprocess.TimeoutExpired:
    print(f"ERROR: command timed out after {seconds}s: {' '.join(cmd)}", file=sys.stderr)
    raise SystemExit(124)
PY
}

run_cli() {
  run "$PYTHON" -m drama_engine.cli.main "$@"
}

run_cli_timed() {
  local seconds="$1"
  shift
  run_timed "$seconds" "$PYTHON" -m drama_engine.cli.main "$@"
}

ensure_database() {
  echo "== 数据库迁移 =="
  run_timed "$DB_TIMEOUT_SECONDS" "$ALEMBIC" upgrade head
}

show_config() {
  echo "== 当前配置（不会打印密钥）=="
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" config show || true
  "$PYTHON" - <<'PY'
from drama_engine.config.settings import get_settings
s = get_settings()
print("LLM:")
print("  provider:", s.llm_provider)
print("  default_model:", s.default_model or "-")
print("  llm_standard_model:", s.llm_standard_model or "-")
print("  openai_configured:", s.is_openai_configured)
print("  deepseek_configured:", s.is_deepseek_configured)
print("WEB:")
print("  provider:", s.web_search_provider or "-")
print("  tavily_configured:", bool(s.tavily_api_key or s.web_search_api_key))
PY
}

run_discovery_if_requested() {
  if [[ "$RUN_DISCOVERY" == "1" ]]; then
    echo "== 运行真实 Web Discovery =="
    run_cli_timed "$DISCOVERY_TIMEOUT_SECONDS" discover \
      --source web \
      --query "2026 热播短剧" \
      --query "短剧 周榜" \
      --query "短剧 热度排行" \
      --query "红果 热播短剧" \
      --limit "$DISCOVERY_LIMIT"
  else
    echo "== 跳过 Discovery =="
    echo "如需重新发现候选：RUN_DISCOVERY=1 bash scripts/run_drama_pipeline.sh"
  fi
}

audit_queue() {
  echo "== Discovery Queue Evidence Audit =="
  run_cli_timed "$AUDIT_TIMEOUT_SECONDS" discovery audit-queue --limit 100 || true
}

choose_candidate() {
  if [[ -n "${CANDIDATE_ID:-}" ]]; then
    echo "$CANDIDATE_ID"
    return
  fi

  "$PYTHON" - <<'PY'
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from drama_engine.config.settings import Settings

async def main():
    engine = create_async_engine(Settings().database_url)
    async with engine.connect() as conn:
        # 1) 优先选最新 Evaluation 为 READY 的候选
        row = (await conn.execute(text('''
            WITH latest_eval AS (
              SELECT DISTINCT ON (candidate_id) *
              FROM candidate_evaluations
              ORDER BY candidate_id, created_at DESC
            )
            SELECT candidate_id::text
            FROM latest_eval
            WHERE candidate_status = 'READY'
            ORDER BY evaluation_score DESC
            LIMIT 1
        '''))).first()
        if row:
            print(row[0])
            return

        # 2) 否则选 Research Queue 中 HotScore 最高候选
        row = (await conn.execute(text('''
            WITH latest_score AS (
              SELECT DISTINCT ON (drama_id) *
              FROM drama_hot_scores
              ORDER BY drama_id, calculated_at DESC, created_at DESC
            )
            SELECT q.drama_id::text
            FROM drama_research_queue q
            JOIN latest_score s ON s.drama_id = q.drama_id
            ORDER BY s.hot_score DESC
            LIMIT 1
        '''))).first()
        if row:
            print(row[0])
            return
    await engine.dispose()

asyncio.run(main())
PY
}

require_candidate() {
  local cid="$1"
  if [[ -z "$cid" ]]; then
    echo "ERROR: 没有可用候选。请先运行：RUN_DISCOVERY=1 bash scripts/run_drama_pipeline.sh" >&2
    exit 1
  fi
}

print_candidate_title() {
  local cid="$1"
  "$PYTHON" - <<PY
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from drama_engine.config.settings import Settings
cid = "$cid"
async def main():
    engine = create_async_engine(Settings().database_url)
    async with engine.connect() as conn:
        row = (await conn.execute(text("select normalized_title from drama_candidates where id=:id"), {"id": cid})).first()
        print(row[0] if row else cid)
    await engine.dispose()
asyncio.run(main())
PY
}

run_research_to_evaluation() {
  local cid="$1"
  echo "== Research -> Candidate Evaluation -> DNA =="
  run_cli_timed "$RESEARCH_TIMEOUT_SECONDS" research run "$cid" || true
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" research candidate show "$cid" || true
  run_cli_timed "$EVALUATION_TIMEOUT_SECONDS" candidate evaluate "$cid"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" candidate evaluation show "$cid"
  run_cli_timed "$DNA_TIMEOUT_SECONDS" dna extract "$cid"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" dna show "$cid"
}

run_creative_pipeline() {
  local cid="$1"

  echo "== Creative Pipeline =="

  run_cli_timed "$BLUEPRINT_TIMEOUT_SECONDS" blueprint generate "$cid"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" blueprint show "$cid"

  if [[ "$USE_LLM" == "1" ]]; then
    run_cli_timed "$OUTLINE_TIMEOUT_SECONDS" outline generate "$cid" --llm
  else
    run_cli_timed "$OUTLINE_TIMEOUT_SECONDS" outline generate "$cid"
  fi

  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" outline show "$cid"

  if [[ "$USE_LLM" == "1" ]]; then
    run_cli_timed "$SCRIPT_GENERATION_TIMEOUT_SECONDS" script generate "$cid" --episodes "$EPISODES" --llm
  else
    run_cli_timed "$SCRIPT_GENERATION_TIMEOUT_SECONDS" script generate "$cid" --episodes "$EPISODES"
  fi

  run_cli_timed "$SCRIPT_EVALUATION_TIMEOUT_SECONDS" script evaluate "$cid"
}

print_final_outputs() {
  local cid="$1"
  echo
  echo "============================================================"
  echo "最终人工审阅输出"
  echo "Candidate: $(print_candidate_title "$cid")"
  echo "Candidate ID: $cid"
  echo "============================================================"

  echo
  echo "# Story Blueprint"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" blueprint show "$cid"

  echo
  echo "# Episode Outline"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" outline show "$cid"

  echo
  echo "# Episode 1"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" script show "$cid" --episode 1 || true

  echo
  echo "# Episode 2"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" script show "$cid" --episode 2 || true

  echo
  echo "# Episode 3"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" script show "$cid" --episode 3 || true

  echo
  echo "# Script Evaluation"
  run_cli_timed "$SHOW_OUTPUT_TIMEOUT_SECONDS" script evaluation show "$cid"
}

integrity_check() {
  echo
  echo "== 数据完整性检查 =="
  "$PYTHON" - <<'PY'
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from drama_engine.config.settings import Settings
checks = [
  ('blueprint_without_candidate', 'select count(*) from story_blueprints b left join drama_candidates c on c.id=b.candidate_id where c.id is null'),
  ('outline_without_blueprint', 'select count(*) from episode_outlines o left join story_blueprints b on b.id=o.blueprint_id where b.id is null'),
  ('script_without_outline', 'select count(*) from generated_scripts s left join episode_outlines o on o.id=s.outline_id where o.id is null'),
  ('evaluation_without_script', 'select count(*) from script_evaluations e where not exists (select 1 from generated_scripts s where s.candidate_id=e.candidate_id)'),
  ('duplicate_blueprints', 'select count(*) from (select candidate_id from story_blueprints group by candidate_id having count(*)>1)x'),
  ('duplicate_outlines', 'select count(*) from (select candidate_id from episode_outlines group by candidate_id having count(*)>1)x'),
  ('duplicate_scripts', 'select count(*) from (select candidate_id,episode_number from generated_scripts group by candidate_id,episode_number having count(*)>1)x'),
  ('duplicate_evaluations', 'select count(*) from (select candidate_id from script_evaluations group by candidate_id having count(*)>1)x'),
]
async def main():
    engine = create_async_engine(Settings().database_url)
    async with engine.connect() as conn:
        for label, sql in checks:
            value = (await conn.execute(text(sql))).scalar()
            print(f"{label}: {value}")
    await engine.dispose()
asyncio.run(main())
PY
}

main() {
  ensure_database
  show_config
  run_discovery_if_requested
  audit_queue

  local cid
  cid="$(choose_candidate | tail -1 | tr -d '[:space:]')"
  require_candidate "$cid"

  echo
  echo "== 选中候选 =="
  echo "Candidate ID: $cid"
  echo "Title: $(print_candidate_title "$cid")"

  run_research_to_evaluation "$cid"
  run_creative_pipeline "$cid"
  integrity_check
  print_final_outputs "$cid"
}

main "$@"

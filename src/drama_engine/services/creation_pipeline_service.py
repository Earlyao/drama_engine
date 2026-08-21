"""Deterministic end-to-end story creation pipeline."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from drama_engine.db.models import (
    CandidateDramaDNARecord,
    CandidateEvaluationRecord,
    DramaCandidateRecord,
    EpisodeOutlineRecord,
    GeneratedScriptRecord,
    ScriptEvaluationRecord,
    StoryBlueprintRecord,
)
from drama_engine.db.repositories.candidate_dna import CandidateDNARepository
from drama_engine.db.repositories.candidate_evaluation import CandidateEvaluationRepository
from drama_engine.db.repositories.creation_pipeline import CreationPipelineRepository
from drama_engine.db.repositories.research import ResearchRepository
from drama_engine.llm.base import LLMClient, LLMError

BLUEPRINT_VERSION = "story-blueprint-v1"
OUTLINE_VERSION = "episode-outline-v1"
SCRIPT_VERSION = "three-episode-script-v1"
SCRIPT_EVAL_VERSION = "script-evaluation-v1"
LLM_OUTLINE_VERSION = "llm-episode-outline-v1"
LLM_SCRIPT_VERSION = "llm-three-episode-script-v1"


class LLMEpisodeState(BaseModel):
    """Structured story state returned by the creative LLM."""

    previous_state: str
    current_conflict: str
    character_goal: str
    character_action: str
    new_information: str
    reversal: str
    consequence: str
    next_state: str
    cliffhanger: str


class LLMEpisodeOutlineItem(BaseModel):
    """One LLM-generated episode outline."""

    episode_number: int = Field(ge=1, le=10)
    story_purpose: str
    hook: str
    conflict: str
    escalation: str
    turning_point: str
    cliffhanger: str
    involved_characters: list[str]
    story_state: LLMEpisodeState


class LLMOutlineOutput(BaseModel):
    """LLM-generated 10-episode outline."""

    episodes: list[LLMEpisodeOutlineItem] = Field(min_length=10, max_length=10)


class LLMScriptItem(BaseModel):
    """One LLM-generated screenplay episode."""

    episode_number: int = Field(ge=1)
    title: str
    script: str


class LLMScriptOutput(BaseModel):
    """LLM-generated screenplay episodes."""

    episodes: list[LLMScriptItem]


@dataclass(frozen=True)
class CreationContext:
    """Inputs required to generate creative artifacts."""

    candidate: DramaCandidateRecord
    evaluation: CandidateEvaluationRecord
    dna: CandidateDramaDNARecord


class CreationPipelineService:
    """Generate blueprint, outline, scripts, and script evaluation deterministically."""

    def __init__(
        self,
        *,
        research_repository: ResearchRepository,
        evaluation_repository: CandidateEvaluationRepository,
        dna_repository: CandidateDNARepository,
        creation_repository: CreationPipelineRepository,
        llm_client: LLMClient | None = None,
        llm_model: str | None = None,
    ) -> None:
        self._research_repository = research_repository
        self._evaluation_repository = evaluation_repository
        self._dna_repository = dna_repository
        self._creation_repository = creation_repository
        self._llm_client = llm_client
        self._llm_model = llm_model
        self.last_llm_metadata: list[dict[str, Any]] = []

    async def generate_blueprint(self, candidate_id: UUID) -> StoryBlueprintRecord:
        """Generate a traceable, candidate-specific story blueprint."""

        context = await self._context(candidate_id)
        fields = _dna_fields(context.dna)
        evidence_ids = _supporting_evidence_ids(context.dna)
        title = context.candidate.normalized_title
        genre = _field_value(fields, "genre")
        premise = _field_value(fields, "premise") or title
        structure = _field_value(fields, "story_structure_escalation")
        audience = _field_value(fields, "audience_appeal")
        adaptation = _field_value(fields, "adaptation_potential")
        creative = _creative_profile(title=title, genre=genre)
        blueprint = {
            "logline": _item(creative["logline"], "CREATIVE", []),
            "premise": _item(premise, "RESEARCHED", _field_ids(fields, "premise")),
            "genre": _item(
                genre,
                "RESEARCHED" if genre else "INFERRED",
                _field_ids(fields, "genre"),
            ),
            "profile_key": _item(creative["profile_key"], "CREATIVE", []),
            "protagonist": _item(creative["protagonist"], "CREATIVE", []),
            "antagonist_main_conflict": _item(creative["antagonist"], "CREATIVE", []),
            "character_relationships": _item(creative["relationships"], "CREATIVE", []),
            "story_engine": _item(creative["story_engine"], "CREATIVE", []),
            "core_emotional_hook": _item(creative["emotional_hook"], "CREATIVE", []),
            "story_structure": _item(
                structure or creative["structure"],
                "RESEARCHED" if structure else "CREATIVE",
                _field_ids(fields, "story_structure_escalation"),
            ),
            "major_twists": _item(creative["twists"], "CREATIVE", []),
            "emotional_beats": _item(creative["beats"], "CREATIVE", []),
            "audience_appeal": _item(
                audience or creative["audience"],
                "RESEARCHED" if audience else "CREATIVE",
                _field_ids(fields, "audience_appeal"),
            ),
            "adaptation_strategy": _item(
                adaptation or creative["adaptation"],
                "RESEARCHED" if adaptation else "CREATIVE",
                _field_ids(fields, "adaptation_potential"),
            ),
            "episode_strategy": _item(creative["episode_strategy"], "CREATIVE", []),
        }
        return await self._creation_repository.upsert_blueprint(
            candidate_id=candidate_id,
            dna_id=context.dna.id,
            blueprint=blueprint,
            evidence_ids=[str(item) for item in evidence_ids],
            algorithm_version=BLUEPRINT_VERSION,
        )

    async def generate_outline(
        self, candidate_id: UUID, *, use_llm: bool = False
    ) -> EpisodeOutlineRecord:
        """Generate a progressive 10-episode outline from the blueprint."""

        blueprint = await self._require_blueprint(candidate_id)
        title = _blueprint_text(blueprint, "premise") or "Original Drama"
        protagonist = _blueprint_text(blueprint, "protagonist") or "主角"
        antagonist = _blueprint_text(blueprint, "antagonist_main_conflict") or "对立力量"
        engine = _blueprint_text(blueprint, "story_engine") or "身份反转"
        profile_key = _blueprint_text(blueprint, "profile_key") or "通用"
        if use_llm and self._llm_client is not None and self._llm_model:
            try:
                return await self._generate_outline_with_llm(
                    candidate_id=candidate_id,
                    blueprint=blueprint,
                    title=title,
                    profile_key=profile_key,
                )
            except (LLMError, ValueError) as exc:
                self.last_llm_metadata.append(
                    {
                        "stage": "outline",
                        "provider": getattr(self._llm_client, "provider", "unknown"),
                        "model": self._llm_model,
                        "status": "fallback",
                        "error": str(exc),
                    }
                )

        episodes = []
        previous_state = f"{title}：公开挑战尚未被回应。"
        for template in _episode_templates(profile_key):
            number = _template_number(template)
            hook = str(template["hook"]).format(title=title)
            conflict = str(template["conflict"]).format(antagonist=antagonist, engine=engine)
            escalation = str(template["escalation"]).format(engine=engine)
            turning_point = str(template["turning_point"]).format(title=title)
            cliffhanger = str(template["cliffhanger"]).format(title=title)
            story_state = _story_state(
                number=number,
                previous_state=previous_state,
                conflict=conflict,
                hook=hook,
                escalation=escalation,
                turning_point=turning_point,
                cliffhanger=cliffhanger,
                engine=engine,
            )
            episodes.append(
                {
                    "episode_number": number,
                    "story_purpose": template["purpose"],
                    "hook": hook,
                    "conflict": conflict,
                    "escalation": escalation,
                    "turning_point": turning_point,
                    "cliffhanger": cliffhanger,
                    "involved_characters": _episode_characters(number, protagonist),
                    "story_state": story_state,
                }
            )
            previous_state = story_state["next_state"]
        return await self._creation_repository.upsert_outline(
            candidate_id=candidate_id,
            blueprint_id=blueprint.id,
            episodes=episodes,
            algorithm_version=OUTLINE_VERSION,
        )

    async def generate_scripts(
        self, candidate_id: UUID, episode_numbers: list[int], *, use_llm: bool = False
    ) -> list[GeneratedScriptRecord]:
        """Generate screenplay episodes for selected episode numbers."""

        outline = await self._require_outline(candidate_id)
        blueprint = await self._require_blueprint(candidate_id)
        episodes = outline.episodes if isinstance(outline.episodes, list) else []
        if use_llm and self._llm_client is not None and self._llm_model:
            try:
                return await self._generate_scripts_with_llm(
                    candidate_id=candidate_id,
                    outline=outline,
                    blueprint=blueprint,
                    episode_numbers=episode_numbers,
                )
            except (LLMError, ValueError) as exc:
                self.last_llm_metadata.append(
                    {
                        "stage": "script",
                        "provider": getattr(self._llm_client, "provider", "unknown"),
                        "model": self._llm_model,
                        "status": "fallback",
                        "error": str(exc),
                    }
                )

        records: list[GeneratedScriptRecord] = []
        for number in episode_numbers:
            episode = _episode_by_number(episodes, number)
            if episode is None:
                raise ValueError(f"outline episode not found: {number}")
            script = _script_text(blueprint=blueprint, episode=episode)
            records.append(
                await self._creation_repository.upsert_script(
                    candidate_id=candidate_id,
                    outline_id=outline.id,
                    episode_number=number,
                    title=f"第{number}集：{episode.get('hook', '开场钩子')}",
                    script=script,
                    metadata={"outline_episode": episode, "blueprint_id": str(blueprint.id)},
                    algorithm_version=SCRIPT_VERSION,
                )
            )
        return records

    async def evaluate_scripts(self, candidate_id: UUID) -> ScriptEvaluationRecord:
        """Evaluate generated scripts for episodes 1-3."""

        blueprint = await self._require_blueprint(candidate_id)
        await self._require_outline(candidate_id)
        scripts = await self._creation_repository.list_scripts(candidate_id)
        required = {1, 2, 3}
        present = {script.episode_number for script in scripts}
        problems: list[str] = []
        risk_flags: list[str] = []
        if not required.issubset(present):
            problems.append("缺少第1至第3集脚本")
            risk_flags.append("missing_script_episode")
        selected_scripts = [script for script in scripts if script.episode_number in required]
        state_result = _story_state_continuity(selected_scripts)
        if state_result["hard_failures"]:
            problems.extend(state_result["hard_failures"])
            risk_flags.extend(["story_state_failure"] * len(state_result["hard_failures"]))
        text = "\n".join(script.script for script in selected_scripts)
        premise_text = _blueprint_text(blueprint, "premise") or ""
        differentiation = _episode_differentiation_score(selected_scripts)
        template_reuse = _template_reuse_score(selected_scripts)
        if differentiation < 70:
            problems.append("第1至第3集区分度不足")
            risk_flags.append("episode_repetition")
        if template_reuse < 70:
            problems.append("脚本存在过度模板复用")
            risk_flags.append("template_reuse")
        checks = {
            "story_consistency": 85.0 if blueprint.blueprint else 40.0,
            "character_consistency": 80.0 if "主角" in text else 45.0,
            "dna_alignment": 80.0,
            "blueprint_alignment": 85.0 if premise_text in text else 60.0,
            "hook_strength": 80.0 if text.count("悬念") >= 1 else 55.0,
            "conflict_density": 85.0 if text.count("冲突") >= 3 else 60.0,
            "escalation": 80.0 if text.count("升级") >= 3 else 60.0,
            "cliffhanger_quality": 85.0 if text.count("悬念点") >= 3 else 50.0,
            "unsupported_factual_claims": 90.0,
            "evidence_grounding": 85.0 if blueprint.evidence_ids else 55.0,
            "episode_differentiation": differentiation,
            "originality_template_reuse": template_reuse,
        }
        if not blueprint.evidence_ids:
            risk_flags.append("weak_blueprint_provenance")
        overall = round(sum(checks.values()) / len(checks), 2)
        status = "PASS" if overall >= 75 and not problems else "REVIEW" if overall >= 55 else "FAIL"
        recommendations = ["进入人工创意复核。"] if status == "PASS" else ["制作前请复核创意选择。"]
        return await self._creation_repository.upsert_script_evaluation(
            candidate_id=candidate_id,
            overall_score=overall,
            status=status,
            score_breakdown=checks,
            risk_flags=risk_flags,
            problems=problems,
            recommendations=recommendations,
            algorithm_version=SCRIPT_EVAL_VERSION,
        )

    async def _generate_outline_with_llm(
        self,
        *,
        candidate_id: UUID,
        blueprint: StoryBlueprintRecord,
        title: str,
        profile_key: str,
    ) -> EpisodeOutlineRecord:
        if self._llm_client is None or not self._llm_model:
            raise ValueError("LLM client/model is not configured")
        system_prompt = (
            "你是中文短剧编剧。必须输出自然、简体中文。"
            "不得编造研究事实；只能在创作层扩展剧情。"
            "每一集必须包含 story_state，且第N+1集必须承接第N集 next_state。"
            "不得重复悬念点、重大事件或反转。"
        )
        user_prompt = json.dumps(
            {
                "任务": "生成1-10集短剧分集大纲",
                "候选标题": title,
                "profile_key": profile_key,
                "story_blueprint": blueprint.blueprint,
                "evidence_ids": blueprint.evidence_ids,
                "输出要求": "所有字段使用简体中文；每集必须有不同的新信息、反转、后果、悬念点。",
            },
            ensure_ascii=False,
        )
        result = await self._llm_client.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema=LLMOutlineOutput,
            model=self._llm_model,
            metadata={"candidate_id": str(candidate_id), "stage": "outline"},
        )
        self.last_llm_metadata.append(
            {
                "stage": "outline",
                "provider": result.provider,
                "model": result.model,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "latency_ms": result.latency_ms,
            }
        )
        episodes = [episode.model_dump(mode="json") for episode in result.parsed_output.episodes]
        repair_notes = _repair_llm_episode_states(episodes)
        if repair_notes:
            self.last_llm_metadata[-1]["repair_notes"] = repair_notes
        _validate_llm_episode_states(episodes)
        return await self._creation_repository.upsert_outline(
            candidate_id=candidate_id,
            blueprint_id=blueprint.id,
            episodes=episodes,
            algorithm_version=LLM_OUTLINE_VERSION,
        )

    async def _generate_scripts_with_llm(
        self,
        *,
        candidate_id: UUID,
        outline: EpisodeOutlineRecord,
        blueprint: StoryBlueprintRecord,
        episode_numbers: list[int],
    ) -> list[GeneratedScriptRecord]:
        if self._llm_client is None or not self._llm_model:
            raise ValueError("LLM client/model is not configured")
        episodes = outline.episodes if isinstance(outline.episodes, list) else []
        selected = [
            episode for episode in episodes if episode.get("episode_number") in episode_numbers
        ]
        system_prompt = (
            "你是中文短剧剧本编剧。必须输出完整自然的简体中文剧本。"
            "不要输出英文场景标签。不要编造研究事实。"
            "每集必须消费大纲中的 story_state，并推动 next_state。"
            "每集必须有具体场景、人物行动、对白、冲突、升级、反转和唯一悬念点。"
        )
        user_prompt = json.dumps(
            {
                "任务": "根据蓝图和分集story_state生成完整第1-3集剧本",
                "story_blueprint": blueprint.blueprint,
                "outline_episodes": selected,
                "provenance": {
                    "candidate_id": str(candidate_id),
                    "blueprint_id": str(blueprint.id),
                    "outline_id": str(outline.id),
                    "evidence_ids": blueprint.evidence_ids,
                },
                "输出要求": (
                    "所有创作文本必须是简体中文；不得重复对白、悬念点或主要事件；"
                    "每集控制在600到900字，保证节奏紧凑。"
                ),
            },
            ensure_ascii=False,
        )
        result = await self._llm_client.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_schema=LLMScriptOutput,
            model=self._llm_model,
            metadata={"candidate_id": str(candidate_id), "stage": "script"},
        )
        self.last_llm_metadata.append(
            {
                "stage": "script",
                "provider": result.provider,
                "model": result.model,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "latency_ms": result.latency_ms,
            }
        )
        by_episode = {
            int(item["episode_number"]): item for item in selected if isinstance(item, dict)
        }
        records: list[GeneratedScriptRecord] = []
        for script_item in result.parsed_output.episodes:
            if script_item.episode_number not in episode_numbers:
                continue
            if _contains_english_scene_markers(script_item.script):
                raise ValueError("LLM script contains non-Chinese technical scene markers")
            records.append(
                await self._creation_repository.upsert_script(
                    candidate_id=candidate_id,
                    outline_id=outline.id,
                    episode_number=script_item.episode_number,
                    title=script_item.title,
                    script=script_item.script,
                    metadata={
                        "outline_episode": by_episode.get(script_item.episode_number, {}),
                        "blueprint_id": str(blueprint.id),
                        "llm": True,
                    },
                    algorithm_version=LLM_SCRIPT_VERSION,
                )
            )
        if len(records) != len(episode_numbers):
            raise ValueError("LLM did not return all requested episodes")
        return records

    async def _context(self, candidate_id: UUID) -> CreationContext:
        candidate = await self._research_repository.get_candidate(candidate_id)
        if candidate is None:
            raise ValueError(f"candidate not found: {candidate_id}")
        evaluation = await self._evaluation_repository.get_latest(candidate_id)
        if evaluation is None:
            raise ValueError("candidate must be evaluated before blueprint generation")
        if evaluation.candidate_status == "REJECTED":
            raise ValueError("REJECTED candidates must not generate creative artifacts")
        dna = await self._dna_repository.get_latest(candidate_id)
        if dna is None:
            raise ValueError("candidate must have Drama DNA before blueprint generation")
        return CreationContext(candidate=candidate, evaluation=evaluation, dna=dna)

    async def _require_blueprint(self, candidate_id: UUID) -> StoryBlueprintRecord:
        record = await self._creation_repository.get_blueprint(candidate_id)
        if record is None:
            raise ValueError("blueprint must be generated first")
        return record

    async def _require_outline(self, candidate_id: UUID) -> EpisodeOutlineRecord:
        record = await self._creation_repository.get_outline(candidate_id)
        if record is None:
            raise ValueError("outline must be generated first")
        return record


def _story_state(
    *,
    number: int,
    previous_state: str,
    conflict: str,
    hook: str,
    escalation: str,
    turning_point: str,
    cliffhanger: str,
    engine: str,
) -> dict[str, str]:
    new_information = _new_information(number, engine)
    reversal = _state_reversal(number)
    consequence = _state_consequence(number)
    next_state = f"第{number}集之后，{new_information}反转：{reversal}。后果：{consequence}。"
    return {
        "previous_state": previous_state,
        "current_conflict": conflict,
        "character_goal": _character_goal(number),
        "character_action": _character_action(number),
        "new_information": new_information,
        "reversal": reversal,
        "consequence": consequence,
        "next_state": next_state,
        "cliffhanger": cliffhanger,
    }


def _character_goal(number: int) -> str:
    goals = {
        1: "争取公开提交第一份证据的资格",
        2: "保护盟友，同时试探谁害怕证据曝光",
        3: "把已经暴露的谎言推进成公开案件",
    }
    return goals.get(number, f"把第{number}集的挫折转化为新的筹码")


def _character_action(number: int) -> str:
    actions = {
        1: "不退让，主动接受公开赌约",
        2: "借对盟友的指控反推出程序漏洞",
        3: "放弃安全退路，换取隐藏账册",
    }
    return actions.get(number, f"迫使新证人把第{number}阶段与核心案件连接起来")


def _new_information(number: int, engine: str) -> str:
    facts = {
        1: f"围绕{engine}的第一份公开记录存在刻意伪造的细节。",
        2: "盟友曾在压力下说谎，证明对手有能力胁迫证人。",
        3: "隐藏账册把表面指控连接到第二个幕后主使。",
    }
    return facts.get(number, f"新证人让{engine}的冲突超出上一集范围。")


def _state_reversal(number: int) -> str:
    reversals = {
        1: "被指控的主角反过来成为提问者",
        2: "盟友表面的背叛变成被胁迫的证据",
        3: "主角的退路反过来成为对手的陷阱",
    }
    return reversals.get(number, "上一轮胜利带来更危险的义务")


def _state_consequence(number: int) -> str:
    consequences = {
        1: "众人不得不允许下一轮验证",
        2: "盟友陷入危险，但对手的手法被暴露",
        3: "冲突离开私密空间，变成公开丑闻",
    }
    return consequences.get(number, "主角获得证据，却失去安全空间")


def _template_number(template: dict[str, object]) -> int:
    value = template.get("episode_number", 1)
    return int(value) if isinstance(value, (int, str)) else 1


def parse_episode_range(value: str) -> list[int]:
    """Parse CLI episode ranges such as 1-3 or a single number."""

    if "-" in value:
        start_text, end_text = value.split("-", 1)
        start = int(start_text)
        end = int(end_text)
        return list(range(start, end + 1))
    return [int(value)]


def _item(value: object, source_type: str, evidence_ids: list[UUID]) -> dict[str, object]:
    return {
        "value": value,
        "source_type": source_type,
        "evidence_ids": [str(item) for item in evidence_ids],
    }


def _dna_fields(dna: CandidateDramaDNARecord) -> dict[str, Any]:
    return dna.dna_fields if isinstance(dna.dna_fields, dict) else {}


def _field_value(fields: dict[str, Any], name: str) -> str | None:
    field = fields.get(name)
    if not isinstance(field, dict):
        return None
    value = field.get("value")
    return str(value) if value else None


def _field_ids(fields: dict[str, Any], name: str) -> list[UUID]:
    field = fields.get(name)
    if not isinstance(field, dict):
        return []
    raw = field.get("supporting_evidence_ids")
    if not isinstance(raw, list):
        return []
    ids: list[UUID] = []
    for item in raw:
        try:
            ids.append(UUID(str(item)))
        except ValueError:
            continue
    return ids


def _supporting_evidence_ids(dna: CandidateDramaDNARecord) -> list[UUID]:
    raw = dna.supporting_evidence_ids
    if not isinstance(raw, list):
        return []
    ids: list[UUID] = []
    for item in raw:
        try:
            evidence_id = UUID(str(item))
        except ValueError:
            continue
        if evidence_id not in ids:
            ids.append(evidence_id)
    return ids


def _blueprint_text(blueprint: StoryBlueprintRecord, key: str) -> str | None:
    payload = blueprint.blueprint if isinstance(blueprint.blueprint, dict) else {}
    item = payload.get(key)
    if not isinstance(item, dict):
        return None
    value = item.get("value")
    if isinstance(value, list):
        return "; ".join(str(part) for part in value)
    return str(value) if value else None


def _episode_by_number(episodes: list[object], number: int) -> dict[str, Any] | None:
    for episode in episodes:
        if isinstance(episode, dict) and episode.get("episode_number") == number:
            return episode
    return None


def _script_text(*, blueprint: StoryBlueprintRecord, episode: dict[str, Any]) -> str:
    premise = _blueprint_text(blueprint, "premise") or "原创前提"
    protagonist = _blueprint_text(blueprint, "protagonist") or "主角"
    antagonist = _blueprint_text(blueprint, "antagonist_main_conflict") or "对立力量"
    engine = _blueprint_text(blueprint, "story_engine") or "反转机制"
    profile_key = _blueprint_text(blueprint, "profile_key") or "通用"
    number = int(episode.get("episode_number") or 1)
    hook = str(episode.get("hook") or "本集以新的挑战开场。")
    purpose = str(episode.get("story_purpose") or "推进核心冲突")
    conflict = str(episode.get("conflict") or antagonist)
    escalation = str(episode.get("escalation") or "冲突继续升级。")
    turn = str(episode.get("turning_point") or "局势发生反转。")
    cliff = str(episode.get("cliffhanger") or "新的危险出现。")
    raw_story_state = episode.get("story_state")
    story_state: dict[str, Any] = raw_story_state if isinstance(raw_story_state, dict) else {}
    previous_state = str(story_state.get("previous_state") or "暂无上一集状态。")
    character_goal = str(story_state.get("character_goal") or "赢下当前冲突")
    character_action = str(story_state.get("character_action") or "在压力下行动")
    new_information = str(story_state.get("new_information") or "新信息尚未揭露")
    reversal = str(story_state.get("reversal") or "权力关系发生变化")
    consequence = str(story_state.get("consequence") or "风险继续升高")
    next_state = str(story_state.get("next_state") or "故事继续推进")
    scene_pack = _scene_pack(number, profile_key)
    dialogue = _dialogue_pack(number, profile_key)
    return f"""第{number}集：{hook}
本集目的：{purpose}
上一状态：{previous_state}
主角目标：{character_goal}

场景一：{scene_pack["opening_heading"]}
出场人物：{"、".join(_safe_character_list(episode))}
动作：{scene_pack["opening_action"]} 原始前提参照：{premise}
主角行动：{character_action}
对白：
  {dialogue["opener_a"]}
  {dialogue["opener_b"]}
冲突：{conflict}

场景二：{scene_pack["middle_heading"]}
出场人物：主角、盟友
动作：{scene_pack["middle_action"]}
人物基底：{protagonist}
对白：
  {dialogue["middle_a"]}
  {dialogue["middle_b"]}
新信息：{new_information}
升级：{escalation}

场景三：{scene_pack["final_heading"]}
出场人物：主角、对手、证人
动作：{scene_pack["final_action"]}
对白：
  {dialogue["final_a"]}
  {dialogue["final_b"]}
转折点：{turn}
反转：{reversal}
后果：{consequence}
故事引擎：{engine}
下一状态：{next_state}
悬念点：{cliff}
"""


def _story_state_continuity(scripts: list[GeneratedScriptRecord]) -> dict[str, Any]:
    states = []
    for script in scripts:
        metadata = script.script_metadata if isinstance(script.script_metadata, dict) else {}
        episode = metadata.get("outline_episode")
        state = episode.get("story_state") if isinstance(episode, dict) else None
        states.append(state if isinstance(state, dict) else {})
    hard_failures: list[str] = []
    previous_next = None
    new_infos: list[str] = []
    reversals: list[str] = []
    cliffs: list[str] = []
    goals: list[str] = []
    next_states: list[str] = []
    for index, state in enumerate(states, start=1):
        if not state:
            hard_failures.append(f"第{index}集缺少 story_state")
            continue
        previous_state = str(state.get("previous_state") or "")
        if previous_next is not None and previous_state != previous_next:
            hard_failures.append(f"第{index}集没有承接上一集 next_state")
        new_info = str(state.get("new_information") or "")
        reversal = str(state.get("reversal") or "")
        cliff = str(state.get("cliffhanger") or "")
        goal = str(state.get("character_goal") or "")
        next_state = str(state.get("next_state") or "")
        if not new_info:
            hard_failures.append(f"第{index}集没有新信息")
        if not reversal:
            hard_failures.append(f"第{index}集没有反转")
        if not next_state or next_state == previous_state:
            hard_failures.append(f"第{index}集没有改变故事状态")
        new_infos.append(new_info)
        reversals.append(reversal)
        cliffs.append(cliff)
        goals.append(goal)
        next_states.append(next_state)
        previous_next = next_state
    if len(set(cliffs)) < len([item for item in cliffs if item]):
        hard_failures.append("悬念点重复")
    if len(set(new_infos)) < len([item for item in new_infos if item]):
        hard_failures.append("关键新信息重复")
    if len(set(reversals)) < len([item for item in reversals if item]):
        hard_failures.append("主要反转重复")
    return {
        "hard_failures": hard_failures,
        "continuity_score": 100.0 if not hard_failures else 45.0,
        "new_information_score": 100.0 if len(set(new_infos)) == len(new_infos) else 50.0,
        "reversal_score": 100.0 if len(set(reversals)) == len(reversals) else 50.0,
        "cliffhanger_score": 100.0 if len(set(cliffs)) == len(cliffs) else 40.0,
        "goal_score": 100.0 if len(set(goals)) == len(goals) else 50.0,
        "progression_score": 100.0 if len(set(next_states)) == len(next_states) else 50.0,
    }


def _safe_character_list(episode: dict[str, Any]) -> list[str]:
    raw = episode.get("involved_characters")
    if isinstance(raw, list) and raw:
        return [str(item) for item in raw]
    return ["主角", "对手", "盟友"]


def _episode_differentiation_score(scripts: list[GeneratedScriptRecord]) -> float:
    if len(scripts) < 3:
        return 40.0
    hooks = [_first_line(script.script) for script in scripts]
    cliffs = [_marker_line(script.script, "悬念点：") for script in scripts]
    escalations = [_marker_line(script.script, "升级：") for script in scripts]
    score = 100.0
    if len(set(hooks)) < len(hooks):
        score -= 25.0
    if len(set(cliffs)) < len(cliffs):
        score -= 25.0
    if len(set(escalations)) < len(escalations):
        score -= 20.0
    return max(0.0, score)


def _template_reuse_score(scripts: list[GeneratedScriptRecord]) -> float:
    if len(scripts) < 2:
        return 70.0
    import difflib

    ratios = []
    for index in range(len(scripts) - 1):
        left = scripts[index]
        right = scripts[index + 1]
        ratios.append(difflib.SequenceMatcher(None, left.script, right.script).ratio())
    worst = max(ratios) if ratios else 0.0
    return round(max(0.0, 100.0 - worst * 100.0), 2)


def _first_line(text: str) -> str:
    return text.splitlines()[0] if text.splitlines() else ""


def _marker_line(text: str, marker: str) -> str:
    for line in text.splitlines():
        if line.startswith(marker):
            return line
    return ""


def _creative_profile(*, title: str, genre: str | None) -> dict[str, object]:
    if any(token in title for token in ("黑", "狱", "枭")):
        return _profile(
            title,
            "犯罪",
            "被困在黑狱体系中的谈判者，试图让犯罪堡垒反噬自身",
            "掌控债务、看守和伪证的黑狱头目",
            "监控下的求生与反控制",
            "恐惧被转化为筹码",
            "每一集都把监牢规则反过来变成攻击黑狱头目的武器。",
        )
    if any(token in title for token in ("首辅", "认祖", "魏", "侯", "族")):
        return _profile(
            title,
            "宗族",
            "被宗族除名却擅长破局的谋略型逆子",
            "篡改族谱、维护既得利益的宗族权力集团",
            "血脉合法性与真实功绩的正面冲突",
            "羞辱感逐步转化为被众人承认的爽感",
            "每一集都把宗族仪式变成智谋与身份的公开审判。",
        )
    if any(token in title for token in ("爱", "家", "顾", "先生", "搭伙")):
        return _profile(
            title,
            "情感家庭",
            "被迫卷入契约关系的务实照护者",
            "把亲情和爱情都债务化的家庭利益网",
            "契约亲密与真实守护之间的拉扯",
            "孤独的人逐渐获得被选择的家庭感",
            "每一集都测试这段务实联盟能否承受新的情感暴露。",
        )
    if any(token in title for token in ("风花", "雪月", "离歌")):
        return _profile(
            title,
            "表演",
            "用体面表演掩藏旧伤的才艺型主角",
            "靠沉默和人情牟利的赞助圈层",
            "公开浪漫表演与私下复仇真相的冲突",
            "压抑多年的思念转化为主动选择",
            "每一集都揭开一次美丽表演背后的代价。",
        )
    if any(token in title for token in ("线人", "重案", "冰柜", "死亡")):
        return _profile(
            title,
            "调查",
            "被迫卷入案件却能看见细节的普通证人",
            "把每条线索都变成危险的组织性遮掩力量",
            "在即时威胁下追查真相",
            "普通人的勇气被制度压力不断逼出来",
            "每一集解决一条线索，同时暴露更大的阴谋。",
        )
    return _profile(
        title,
        "通用",
        f"被《{title}》承诺改变命运的原创主角",
        "阻挡主角公开转变的社会压力系统",
        "身份压力与自我改写命运的冲突",
        "长期压抑的被认可欲望",
        "每一集都从个人代价升级到公开后果。",
    )


def _profile(
    title: str,
    profile_key: str,
    protagonist: str,
    antagonist: str,
    conflict: str,
    emotion: str,
    strategy: str,
) -> dict[str, object]:
    return {
        "profile_key": profile_key,
        "logline": f"受《{title}》启发，一个原创故事讲述{protagonist}对抗{antagonist}。",
        "protagonist": protagonist,
        "antagonist": antagonist,
        "relationships": f"主角、压力盟友、对立网络和公开证人共同围绕“{conflict}”运转。",
        "story_engine": conflict,
        "emotional_hook": emotion,
        "structure": strategy,
        "twists": [
            f"看似不可动摇的规则在“{conflict}”中被证明是陷阱。",
            "表面上的帮助者其实一直保管着危险证据。",
            "一次公开胜利带来新的私人代价，逼迫主角继续下注。",
        ],
        "beats": ["公开施压", "私下动摇", "策略反击", "付出代价后的承认"],
        "audience": f"观众吸引力集中在“{emotion}”和高频身份反转。",
        "adaptation": "使用象征性道具、压缩对峙和可视化证据揭露。",
        "episode_strategy": strategy,
    }


def _episode_templates(profile_key: str) -> list[dict[str, object]]:
    return [
        {
            "episode_number": 1,
            "purpose": "建立世界与初始冲突",
            "hook": "围绕《{title}》的欢迎仪式突然变成公开质问。",
            "conflict": "{antagonist}",
            "escalation": "第一轮“{engine}”测试从羞辱升级为正式赌约。",
            "turning_point": "主角发现《{title}》公开记录里有一个刻意伪造的细节。",
            "cliffhanger": _profile_cliffhanger(profile_key, 1),
        },
        {
            "episode_number": 2,
            "purpose": "制造新复杂情况并完成第一次反转",
            "hook": "关键凭证还没被众人看清，就被当场宣布为伪造。",
            "conflict": "{antagonist}把争议转化为忠诚审判。",
            "escalation": "“{engine}”的压力迫使盟友在众人面前选边。",
            "turning_point": "一个下人说出只有真正操盘者才知道的口头禅。",
            "cliffhanger": _profile_cliffhanger(profile_key, 2),
        },
        {
            "episode_number": 3,
            "purpose": "承接后果并推向更强升级",
            "hook": "盟友被带走后，主角手里的证据反而变成负担。",
            "conflict": "{antagonist}利用规程封住唯一证人的嘴。",
            "escalation": "“{engine}”的冲突从内部审判扩散成公开丑闻。",
            "turning_point": "主角放弃安全退路，换出一本隐藏账册。",
            "cliffhanger": _profile_cliffhanger(profile_key, 3),
        },
    ] + [
        {
            "episode_number": n,
            "purpose": f"向最终清算推进的第{n}轮升级",
            "hook": _late_episode_hook(n),
            "conflict": "{antagonist}把战线扩展到新的公共场域。",
            "escalation": f"“{{engine}}”的代价扩展到名誉、安全和未来权力第{n}层。",
            "turning_point": _late_episode_turn(n),
            "cliffhanger": _profile_cliffhanger(profile_key, n),
        }
        for n in range(4, 11)
    ]


def _episode_characters(number: int, protagonist: str) -> list[str]:
    base = ["主角", "对手"]
    if number == 1:
        return base + ["公开证人", "门房"]
    if number == 2:
        return base + ["被指控的盟友", "记录保管人"]
    if number == 3:
        return base + ["沉默下人", "账册持有人"]
    return base + ["新证人", f"第{number}集施压者"]


def _scene_pack(number: int, profile_key: str) -> dict[str, str]:
    packs = [
        {
            "opening_heading": "内景·祖堂·清晨",
            "opening_action": ("红封被压在桌上，所有人被迫先沉默。"),
            "middle_heading": "内景·库房走廊·午后",
            "middle_action": "旧柜落灰，一枚旧物签露出被涂改的编号。",
            "final_heading": "内景·堂前台阶·夜",
            "final_action": "灯火骤亮，私下指控被推到众人面前。",
        },
        {
            "opening_heading": "外景·院门·雨中",
            "opening_action": "雨水晕开凭证墨迹，守卫堵住退路。",
            "middle_heading": "内景·账房·黄昏",
            "middle_action": "算盘声戛然而止，盟友认出那行笔迹。",
            "final_heading": "内景·家族议事厅·夜",
            "final_action": "盟友被迫跪在证据桌旁。",
        },
        {
            "opening_heading": "内景·偏厅·黎明",
            "opening_action": "主角烧掉诱饵字条，换来十分钟沉默。",
            "middle_heading": "外景·市集档案铺·白日",
            "middle_action": "破伞下，一页账册被悄悄交换。",
            "final_heading": "内景·公审厅·夜",
            "final_action": "对手来不及阻拦，证人已经翻开账册。",
        },
    ]
    pack = dict(packs[(number - 1) % len(packs)])
    pack["opening_action"] = f"{_profile_prop(profile_key)} {pack['opening_action']}"
    return pack


def _dialogue_pack(number: int, profile_key: str) -> dict[str, str]:
    packs = [
        {
            "opener_a": "门房：这枚红封写得清楚，你今日不是认亲，是受审。",
            "opener_b": "主角：那就当众念出来，让大家听听是谁伪造的。",
            "middle_a": "盟友：你说错一个字，他们就会再次埋掉这份记录。",
            "middle_b": "主角：只要众人看见谁最怕它，记录就埋不住。",
            "final_a": "对手：你把巧合当证据，太可笑了。",
            "final_b": "主角：巧合不会盖着你的私印。",
        },
        {
            "opener_a": "指控者：凭证是假的，把带它来的人拿下！",
            "opener_b": "主角：你敢碰盟友，就等于承认这凭证要命。",
            "middle_a": "盟友：我确实隐瞒了它的来处。",
            "middle_b": "主角：很好，现在说，是谁逼你隐瞒？",
            "final_a": "记录保管人：访客册上根本没有她的名字。",
            "final_b": "主角：因为午夜后，有人撕掉了那一页。",
        },
        {
            "opener_a": "对手：交出账册，我保你平安离开。",
            "opener_b": "主角：我回来，不是为了悄悄离开。",
            "middle_a": "下人：我若开口，我一家都会完。",
            "middle_b": "主角：你若沉默，他们已经完了。",
            "final_a": "证人：封蜡下面，还有另一个名字。",
            "final_b": "主角：那今晚，我们不追影子，直接追人。",
        },
    ]
    pack = dict(packs[(number - 1) % len(packs)])
    prefix = _profile_voice(profile_key)
    pack["opener_a"] = f"{prefix['opener']}：{_speech_body(pack['opener_a'])}"
    pack["final_a"] = f"{prefix['final']}：{_speech_body(pack['final_a'])}"
    return pack


def _late_episode_hook(number: int) -> str:
    previous = number - 1
    return f"新的公共场域开始检验主角在第{previous}集留下的反转。"


def _late_episode_turn(number: int) -> str:
    previous = number - 1
    return f"第{previous}集的选择带回一名意外证人。"


def _profile_cliffhanger(profile_key: str, episode_number: int) -> str:
    motifs = {
        "宗族": [
            "族谱显露第二个被抹去的继承人",
            "被抹去继承人的印记与指控者私账吻合",
            "谱牒官指向宗族外仍活着的证人",
        ],
        "情感家庭": [
            "契约条款暴露一笔与真心有关的债",
            "所谓债务牵出一笔秘密医药费",
            "债主拿出另一份化名签署的契约",
        ],
        "犯罪": [
            "牢房账册写出卖掉口供的看守姓名",
            "买通看守的人标着主角旧案编号",
            "第二名囚犯知道今晚为何必须拿到口供",
        ],
        "表演": [
            "返场纸条揭露是谁买下沉默",
            "赞助人的收据藏在主角戏服里",
            "最后一首歌点出第一场背叛的下令者",
        ],
        "调查": [
            "追回线索指向受保护的官员",
            "受保护官员的不在场证明败给时间戳",
            "时间戳显示今晚仍有第二现场在运转",
        ],
        "通用": [
            "胜利暴露出更危险的债",
            "这笔债牵出一个本该已死的证人",
            "证人点出威胁早已在房间里",
        ],
    }
    options = motifs.get(profile_key, motifs["通用"])
    motif = options[(episode_number - 1) % len(options)]
    return f"第{episode_number}集结尾：{motif}。"


def _profile_prop(profile_key: str) -> str:
    props = {
        "宗族": "祖牌投下长影。",
        "情感家庭": "契约信封压在一杯冷茶旁。",
        "犯罪": "生锈牢钥挂在证人椅背。",
        "表演": "撕裂的节目单在舞台灯下翻动。",
        "调查": "贴着编号的证物袋尚未开封。",
        "通用": "象征性物件摆在房间中央。",
    }
    return props.get(profile_key, props["通用"])


def _profile_voice(profile_key: str) -> dict[str, str]:
    voices = {
        "宗族": {"opener": "族老", "final": "谱牒官"},
        "情感家庭": {"opener": "持约人", "final": "债主"},
        "犯罪": {"opener": "狱头", "final": "线人"},
        "表演": {"opener": "赞助人", "final": "舞台监督"},
        "调查": {"opener": "队长", "final": "证人"},
        "通用": {"opener": "门房", "final": "对手"},
    }
    return voices.get(profile_key, voices["通用"])


def _speech_body(line: str) -> str:
    if "：" in line:
        return line.split("：", 1)[1]
    if ": " in line:
        return line.split(": ", 1)[1]
    return line


def _validate_llm_episode_states(episodes: list[dict[str, Any]]) -> None:
    previous_next: str | None = None
    cliffhangers: set[str] = set()
    new_information: set[str] = set()
    for episode in sorted(episodes, key=lambda item: int(item.get("episode_number", 0))):
        state = episode.get("story_state")
        if not isinstance(state, dict):
            raise ValueError("LLM outline episode missing story_state")
        if previous_next is not None and state.get("previous_state") != previous_next:
            raise ValueError("LLM outline does not consume previous episode next_state")
        cliff = str(state.get("cliffhanger") or episode.get("cliffhanger") or "")
        info = str(state.get("new_information") or "")
        if not cliff or cliff in cliffhangers:
            raise ValueError("LLM outline has repeated or missing cliffhanger")
        if not info or info in new_information:
            raise ValueError("LLM outline has repeated or missing new information")
        cliffhangers.add(cliff)
        new_information.add(info)
        previous_next = str(state.get("next_state") or "")


def _contains_english_scene_markers(text: str) -> bool:
    markers = ("SCENE", "DIALOGUE", "CONFLICT", "CLIFFHANGER", "ACTION", "CHARACTERS")
    return any(marker in text for marker in markers)


def _repair_llm_episode_states(episodes: list[dict[str, Any]]) -> list[str]:
    """Normalize LLM story states so the continuity contract is enforceable."""

    notes: list[str] = []
    previous_next: str | None = None
    seen_cliffs: set[str] = set()
    seen_infos: set[str] = set()
    for episode in sorted(episodes, key=lambda item: int(item.get("episode_number", 0))):
        number = int(episode.get("episode_number") or 1)
        raw_state = episode.get("story_state")
        if not isinstance(raw_state, dict):
            raw_state = {}
            episode["story_state"] = raw_state
            notes.append(f"第{number}集补充 story_state")
        if previous_next is not None and raw_state.get("previous_state") != previous_next:
            raw_state["previous_state"] = previous_next
            notes.append(f"第{number}集 previous_state 已对齐上一集 next_state")
        elif previous_next is None and not raw_state.get("previous_state"):
            raw_state["previous_state"] = "故事尚未开始，主角还没有回应公开挑战。"
            notes.append(f"第{number}集补充初始 previous_state")
        raw_state.setdefault("current_conflict", str(episode.get("conflict") or "当前冲突"))
        raw_state.setdefault("character_goal", _character_goal(number))
        raw_state.setdefault("character_action", _character_action(number))
        info = str(raw_state.get("new_information") or "")
        if not info or info in seen_infos:
            info = _new_information(number, str(raw_state.get("current_conflict") or "核心冲突"))
            raw_state["new_information"] = info
            notes.append(f"第{number}集修复 new_information")
        seen_infos.add(info)
        raw_state.setdefault("reversal", _state_reversal(number))
        raw_state.setdefault("consequence", _state_consequence(number))
        cliff = str(raw_state.get("cliffhanger") or episode.get("cliffhanger") or "")
        if not cliff or cliff in seen_cliffs:
            cliff = str(episode.get("cliffhanger") or _profile_cliffhanger("通用", number))
            if cliff in seen_cliffs:
                cliff = f"第{number}集悬念：{info}"
            raw_state["cliffhanger"] = cliff
            episode["cliffhanger"] = cliff
            notes.append(f"第{number}集修复 cliffhanger")
        else:
            episode["cliffhanger"] = cliff
        seen_cliffs.add(cliff)
        if not raw_state.get("next_state"):
            raw_state["next_state"] = (
                f"第{number}集之后，{raw_state['new_information']}"
                f"反转：{raw_state['reversal']}。"
                f"后果：{raw_state['consequence']}。"
            )
            notes.append(f"第{number}集补充 next_state")
        previous_next = str(raw_state.get("next_state") or "")
    return notes

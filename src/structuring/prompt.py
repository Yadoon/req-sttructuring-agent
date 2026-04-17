"""Prompt builders for the structured requirement workflow."""

from __future__ import annotations

import json

from structuring.protocol import ExtractionResult, PromptContext, QuestionPlan, WorkflowStatus
from pydantic import BaseModel, ConfigDict, Field


class ExtractionToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    document: dict
    missing_fields: list[dict] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)


def build_extraction_prompt(
    context: PromptContext | str,
    skill: dict | None = None,
    similar_cases: list[dict] | None = None,
) -> list[dict]:
    if isinstance(context, str):
        context = PromptContext(
            skill_name=(skill or {}).get("skill", "unknown"),
            skill_spec=skill or {},
            current_document=None,
            missing_fields=[],
            conversation_history=[{"role": "user", "content": context}],
            similar_cases=similar_cases or [],
        )
    return [
        {"role": "system", "content": _build_extraction_system_prompt(context)},
        {"role": "user", "content": _build_extraction_user_prompt(context)},
    ]


def build_question_plan_prompt(context: PromptContext) -> list[dict]:
    return [
        {"role": "system", "content": _build_question_plan_system_prompt(context)},
        {"role": "user", "content": _build_question_plan_user_prompt(context)},
    ]


def build_validation_prompt(context: PromptContext, candidate_json: dict) -> list[dict]:
    user = (
        "请校验以下候选结果是否符合 schema 和当前 skill 约束。\n\n"
        f"候选结果:\n```json\n{json.dumps(candidate_json, ensure_ascii=False, indent=2)}\n```"
    )
    return [
        {"role": "system", "content": _build_validation_system_prompt(context)},
        {"role": "user", "content": user},
    ]


def build_extraction_tool_spec() -> dict:
    """Return the Claude/OpenAI tool schema for structured extraction."""
    schema = ExtractionToolResult.model_json_schema()
    schema.pop("title", None)
    return {
        "name": "extract_requirement",
        "description": "Extract a structured requirement document with missing field tracking.",
        "parameters": schema,
    }


def build_question_plan_tool_spec() -> dict:
    """Return the Claude/OpenAI tool schema for question planning."""
    schema = QuestionPlan.model_json_schema()
    schema.pop("title", None)
    return {
        "name": "build_question_plan",
        "description": "Generate the next 1 to 3 follow-up questions from missing fields.",
        "parameters": schema,
    }


def build_extraction_prompt_legacy(
    user_input: str,
    skill: dict,
    similar_cases: list[dict] | None = None,
) -> list[dict]:
    return build_extraction_prompt(user_input, skill=skill, similar_cases=similar_cases)


def build_refine_prompt(
    user_input: str,
    skill: dict,
    extracted_so_far: dict,
    missing_fields: list[dict],
) -> list[dict]:
    normalized_missing = [_normalize_missing_field(field) for field in missing_fields]
    context = PromptContext(
        skill_name=skill.get("skill", "unknown"),
        skill_spec=skill,
        current_document=None,
        missing_fields=normalized_missing,
        conversation_history=[{"role": "user", "content": user_input}],
        similar_cases=[],
    )
    user = (
        "你正在基于已抽取结果补全缺失字段。\n\n"
        f"当前已抽取结果:\n```json\n{json.dumps(extracted_so_far, ensure_ascii=False, indent=2)}\n```\n"
        f"缺失字段:\n```json\n{json.dumps(normalized_missing, ensure_ascii=False, indent=2)}\n```\n"
        f"原始用户输入:\n{user_input}"
    )
    return [
        {
            "role": "system",
            "content": _build_refine_system_prompt(context)
            + "\noutput_rules: return exactly one JSON object, with no markdown fences, no commentary, and no extra text before or after."
            + "\nfield_rule: use missing_fields exactly; do not emit MissingFields, Missing Fields, or localized aliases.",
        },
        {"role": "user", "content": user},
    ]


def _build_extraction_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    target_schema = skill.get("target_schema", "RequirementDocument")
    question_order = skill.get("question_order", [])
    required_groups = skill.get("required_groups", [])
    field_strategy = skill.get("field_strategy", {})
    fields = skill.get("fields", [])

    schema_lines = []
    for field in fields:
        req = "required" if field.get("required") else "optional"
        line = f"- {field['name']} ({field.get('type', 'string')}, {req}): {field.get('ask', '')}"
        if field.get("pitfall"):
            line += f" | pitfall: {field['pitfall']}"
        schema_lines.append(line)

    strategy_lines = []
    for group, spec in field_strategy.items():
        strategy_lines.append(
            f"- {group}: required={spec.get('required', False)}, purpose={spec.get('purpose', '')}"
        )

    mapping_note = (
        "mapping_rule: a legacy field can contribute to SourceFact, DerivedLogic, and TestCase "
        "with different roles; do not treat DerivedLogic as a replacement target."
    )

    return (
        "你是结构化需求抽取器。\n"
        "任务：从输入中抽取事实、逻辑和候选测试信息，严格遵守 schema。\n"
        "不要编造信息，不确定的内容必须留空或进入 missing_fields。\n"
        "统一字段名，只允许 missing_fields，不要输出 MissingFields 或 Missing Fields。\n\n"
        "missing_fields 每一项必须使用 path / reason / priority 三个字段，path 代表缺失字段路径，优先使用 path，不要使用 field 或 name 作为输出字段名。\n\n"
        f"skill: {context.skill_name}\n"
        f"target_schema: {target_schema}\n"
        f"question_order: {question_order}\n"
        f"required_groups: {required_groups}\n\n"
        "skill 字段:\n"
        + "\n".join(schema_lines)
        + "\n\n"
        "field_strategy:\n"
        + "\n".join(strategy_lines)
        + "\n"
        + mapping_note
        + "\n\n"
        + _format_context_history(context)
        + _format_similar_cases(context.similar_cases)
        + "\n输出要求：只输出 JSON，不要解释。"
    )


def _build_extraction_user_prompt(context: PromptContext) -> str:
    current_document = ""
    if context.current_document is not None:
        current_document = (
            "Current structured document:\n"
            f"```json\n{json.dumps(context.current_document.model_dump(), ensure_ascii=False, indent=2)}\n```\n\n"
        )

    return (
        "Please extract a structured result based on the current skill and shared context.\n\n"
        + current_document
        + f"Latest user input:\n{_latest_user_input(context)}"
    )


def _build_question_plan_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    return (
        "你是需求问询规划器。\n"
        "任务：根据缺失字段生成 1 到 3 个最关键的问题。\n"
        "问题要具体、可回答、且只问会影响结构化结果完整性的内容。\n"
        "不要重复已知信息。\n"
        "统一字段名，只允许 missing_fields，不要输出 MissingFields 或 Missing Fields。\n\n"
        "missing_fields 每一项必须使用 path / reason / priority 三个字段，path 代表缺失字段路径，优先使用 path，不要使用 field 或 name 作为输出字段名。\n\n"
        f"skill: {context.skill_name}\n"
        f"target_schema: {skill.get('target_schema', 'RequirementDocument')}\n"
        f"question_order: {skill.get('question_order', [])}\n"
        f"required_groups: {skill.get('required_groups', [])}\n\n"
        "mapping_rule: prioritize missing facts first, then rule inputs, then test design inputs.\n\n"
        "输出要求：只输出 JSON。"
    )


def _build_question_plan_user_prompt(context: PromptContext) -> str:
    return (
        "请根据当前缺失字段生成下一轮问询。\n\n"
        f"当前缺失字段:\n```json\n{json.dumps([m.model_dump() for m in context.missing_fields], ensure_ascii=False, indent=2)}\n```"
    )


def _build_validation_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    return (
        "你是结构化结果校验器。\n"
        "检查字段类型、枚举、ID 格式、引用完整性、事实与逻辑的矛盾关系。\n"
        "输出只允许 JSON。\n\n"
        f"skill: {context.skill_name}\n"
        f"target_schema: {skill.get('target_schema', 'RequirementDocument')}"
    )


def _build_refine_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    return (
        "你是结构化需求补全器。\n"
        "只补全当前缺失字段，保留已有值，不要重写整个文档。\n"
        "如果仍然缺信息，继续返回缺失字段。\n\n"
        f"required_groups: {skill.get('required_groups', [])}\n"
        "mapping_rule: preserve SourceFact values; only derive DerivedLogic from grouped inputs.\n"
        "output_rules: return exactly one JSON object, with no markdown fences, no commentary, and no extra text before or after.\n"
        "field_rule: use missing_fields exactly; do not emit MissingFields, Missing Fields, or localized aliases.\n"
        "missing_fields item schema: {\"path\": string, \"reason\": string, \"priority\": \"high|medium|low\"}; do not use field/name/suggested_question as top-level keys."
    )


def _format_context_history(context: PromptContext) -> str:
    if not context.conversation_history:
        return ""
    lines = ["历史对话:"]
    for turn in context.conversation_history:
        lines.append(f"- {turn.role}: {turn.content}")
    return "\n".join(lines) + "\n"


def _format_similar_cases(similar_cases: list[dict]) -> str:
    if not similar_cases:
        return ""
    lines = ["相似案例:"]
    for idx, case in enumerate(similar_cases[:3], 1):
        lines.append(f"- case {idx}: {case.get('text', '')[:500]}")
    return "\n".join(lines) + "\n"


def _latest_user_input(context: PromptContext) -> str:
    for turn in reversed(context.conversation_history):
        if turn.role == "user":
            return turn.content
    return ""


def _normalize_missing_field(field: dict) -> dict:
    if "path" in field and "reason" in field:
        return {
            "path": field["path"],
            "reason": field["reason"],
            "priority": field.get("priority", "high"),
        }

    name = field.get("name", "unknown")
    reason = field.get("ask") or field.get("pitfall") or "Missing required field"
    priority = "high" if field.get("required", False) else "medium"
    return {"path": name, "reason": reason, "priority": priority}


__all__ = [
    "build_extraction_prompt",
    "build_extraction_prompt_legacy",
    "build_extraction_tool_spec",
    "build_question_plan_prompt",
    "build_question_plan_tool_spec",
    "build_refine_prompt",
    "build_validation_prompt",
]

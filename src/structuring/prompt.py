"""Prompt builders for the structured requirement workflow."""

from __future__ import annotations

import json
from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from structuring.protocol import PromptContext, RequirementPatch, RequirementInitialResult, WorkflowStatus
from structuring.schema import AtomicActionPlanDraft, RequirementDraft


class ExtractionToolResult(RequirementInitialResult):
    model_config = ConfigDict(extra="forbid")


class SuggestionToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggested_document: dict


class BackfillTestCasesToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_patch: "BackfillPatchDraft"


class BackfillPreconditionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    scope: str
    value: str


class BackfillTestStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    action: str
    target: str | None = None
    expected: str | None = None


class BackfillTestAssertionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    target: str | None = None
    expected_value: str | None = None


class BackfillTestCaseDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str | None = None
    title: str
    test_level: str
    type: str
    preconditions: list[BackfillPreconditionDraft] = Field(default_factory=list)
    steps: list[BackfillTestStepDraft] = Field(default_factory=list)
    assertions: list[BackfillTestAssertionDraft] = Field(default_factory=list)


class BackfillRouteStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    action: str
    target: str | None = None
    expected: str | None = None
    condition: str | None = None


class BackfillBranchRuleDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    when: str
    then: str


class BackfillAtomicActionPlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str | None = None
    case_id: str | None = None
    title: str
    route_steps: list[BackfillRouteStepDraft] = Field(default_factory=list)
    branch_rules: list[BackfillBranchRuleDraft] = Field(default_factory=list)
    expected_outcomes: list[str] = Field(default_factory=list)


class BackfillPatchDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_cases: list[BackfillTestCaseDraft] = Field(default_factory=list)
    atomic_action_plans: list[BackfillAtomicActionPlanDraft] = Field(default_factory=list)


BackfillTestCaseDraft.model_rebuild()
BackfillAtomicActionPlanDraft.model_rebuild()
BackfillPatchDraft.model_rebuild()
BackfillTestCasesToolResult.model_rebuild()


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
            pending_items=[],
            conversation_history=[{"role": "user", "content": context}],
            similar_cases=similar_cases or [],
        )
    return [
        {"role": "system", "content": _build_initial_extraction_system_prompt(context)},
        {"role": "user", "content": _build_initial_extraction_user_prompt(context)},
    ]


def build_validation_prompt(context: PromptContext, candidate_json: dict) -> list[dict]:
    user = (
        "Validate whether the following candidate result matches the schema and current skill constraints.\n\n"
        f"Candidate result:\n```json\n{json.dumps(candidate_json, ensure_ascii=False, indent=2)}\n```"
    )
    return [
        {"role": "system", "content": _build_validation_system_prompt(context)},
        {"role": "user", "content": user},
    ]


def build_extraction_tool_spec() -> dict:
    schema = ExtractionToolResult.model_json_schema()
    schema.pop("title", None)
    schema["description"] = "Top-level result must always include document and pending_items."
    required = set(schema.get("required", []))
    required.update({"document", "pending_items"})
    schema["required"] = sorted(required)
    _tighten_requirement_draft_schema(
        schema,
        required_fields=[
            "schema_version",
            "metadata",
            "activity",
            "checkin",
            "time",
            "eligibility",
            "participation",
            "source_facts",
            "pending_items",
        ],
    )
    _tighten_required_fields(
        schema,
        {
            "DraftMetadata": ["project_id"],
            "ActivityInfoDraft": ["name"],
            "CheckinInfoDraft": ["method"],
            "TimeInfoDraft": ["start", "end"],
            "SourceFactDraft": ["text"],
        },
    )
    return {
        "name": "extract_requirement",
        "description": "Extract a structured requirement document with pending item tracking.",
        "parameters": schema,
    }


def _tighten_requirement_draft_schema(schema: dict, *, required_fields: list[str]) -> None:
    if not isinstance(schema, dict):
        return
    if schema.get("title") == "RequirementDraft" and isinstance(schema.get("properties"), dict):
        schema["required"] = list(required_fields)
        return
    for value in schema.values():
        if isinstance(value, dict):
            _tighten_requirement_draft_schema(value, required_fields=required_fields)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _tighten_requirement_draft_schema(item, required_fields=required_fields)


def _tighten_required_fields(schema: dict, required_map: dict[str, list[str]]) -> None:
    if not isinstance(schema, dict):
        return
    title = schema.get("title")
    if isinstance(title, str) and title in required_map and isinstance(schema.get("properties"), dict):
        schema["required"] = list(required_map[title])
    for value in schema.values():
        if isinstance(value, dict):
            _tighten_required_fields(value, required_map)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _tighten_required_fields(item, required_map)


def build_requirement_patch_tool_spec() -> dict:
    schema = RequirementPatch.model_json_schema()
    schema.pop("title", None)
    schema["description"] = "Top-level result must always include document and pending_items."
    return {
        "name": "patch_requirement",
        "description": "Return an incremental patch for the current requirement document.",
        "parameters": schema,
    }


def build_atomic_action_plan_tool_spec() -> dict:
    schema = AtomicActionPlanDraft.model_json_schema()
    schema.pop("title", None)
    return {
        "name": "build_atomic_action_plan",
        "description": "Generate a linear execution-path plan from a test case and its preconditions.",
        "parameters": schema,
    }


def build_suggestion_tool_spec() -> dict:
    schema = deepcopy(SuggestionToolResult.model_json_schema())
    schema.pop("title", None)
    return {
        "name": "suggest_final_requirement",
        "description": "Generate a complete candidate requirement document. Return only suggested_document; the backend completes and validates it.",
        "parameters": schema,
    }


def build_backfill_test_cases_tool_spec() -> dict:
    schema = deepcopy(BackfillTestCasesToolResult.model_json_schema())
    schema.pop("title", None)
    return {
        "name": "backfill_test_cases",
        "description": "Generate a minimal incremental patch. Return only document_patch with new test cases and matching atomic action plans.",
        "parameters": schema,
    }


def build_backfill_test_cases_prompt(
    current_document: dict,
    *,
    count: int = 3,
    strictness: str = "balanced",
    include_logic: bool = True,
    session_id: str | None = None,
    current_stage: str | None = None,
    skill_name: str | None = None,
) -> list[dict]:
    system = [
        "You are a test case backfill engine.",
        "Return only the tool call for backfill_test_cases.",
        "Return only document_patch.",
        "Use the existing draft as the source of truth.",
        "Treat the output as a patch, not a full document.",
        "Only add new items inside document_patch.test_cases and document_patch.atomic_action_plans.",
        "Do not modify existing items.",
        "Do not invent extra sections, explanation text, or wrapper keys.",
        "Return document_patch as a JSON object, not a JSON string.",
        "Do not wrap arrays or objects in quotes.",
        "Use standard JSON escaping for any quotation marks inside text.",
        "Use only the declared schema fields. Do not invent new field names.",
        f"count: {count}",
        f"strictness: {strictness}",
        f"include_logic: {include_logic}",
    ]
    if session_id:
        system.append(f"session_id: {session_id}")
    if current_stage:
        system.append(f"current_stage: {current_stage}")
    if skill_name:
        system.append(f"skill_name: {skill_name}")

    user_payload = {
        "current_document": current_document,
        "count": count,
        "strictness": strictness,
        "include_logic": include_logic,
    }
    user = f"Backfill incremental test artifacts as a patch.\n{json.dumps(user_payload, ensure_ascii=False, indent=2)}"
    return [{"role": "system", "content": "\n".join(system)}, {"role": "user", "content": user}]


def build_suggestion_prompt(
    current_document: dict,
    *,
    scope: str = "all",
    strictness: str = "balanced",
    include_test_cases: bool = True,
    include_logic: bool = True,
    session_id: str | None = None,
    current_stage: str | None = None,
    skill_name: str | None = None,
) -> list[dict]:
    context = PromptContext(
        skill_name=skill_name or "generic",
        skill_spec={},
        current_document=current_document,
        pending_items=[],
        conversation_history=[],
        similar_cases=[],
    )
    system = [
        "You are a requirement completion engine.",
        "Return only the tool call for suggest_final_requirement.",
        "Do not ask questions.",
        "Do not invent facts.",
        "Do not return empty tool args.",
        "Return a non-empty suggested_document.",
        "Prefer the most complete valid candidate you can infer.",
        "Use the draft as the source of truth.",
        "Output must be valid JSON object shape.",
        f"scope: {scope}",
        f"strictness: {strictness}",
        f"include_test_cases: {include_test_cases}",
        f"include_logic: {include_logic}",
    ]
    if session_id:
        system.append(f"session_id: {session_id}")
    if current_stage:
        system.append(f"current_stage: {current_stage}")

    user_payload = {
        "current_document": current_document,
        "scope": scope,
        "strictness": strictness,
        "include_test_cases": include_test_cases,
        "include_logic": include_logic,
    }
    if session_id:
        user_payload["session_id"] = session_id
    if current_stage:
        user_payload["current_stage"] = current_stage

    user = (
        "Complete the draft document into a final candidate.\n"
        "Return only a non-empty suggested_document JSON object.\n"
        f"{json.dumps(user_payload, ensure_ascii=False, indent=2)}"
    )
    return [{"role": "system", "content": "\n".join(system)}, {"role": "user", "content": user}]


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
    pending_items: list[dict],
) -> list[dict]:
    normalized_pending = [_normalize_pending_item(field) for field in pending_items]
    context = PromptContext(
        skill_name=skill.get("skill", "unknown"),
        skill_spec=skill,
        current_document=None,
        pending_items=normalized_pending,
        conversation_history=[{"role": "user", "content": user_input}],
        similar_cases=[],
    )
    user = (
        "You are completing the currently pending items based on the extracted result.\n\n"
        f"Current extracted result:\n```json\n{json.dumps(extracted_so_far, ensure_ascii=False, indent=2)}\n```\n"
        f"pending_items:\n```json\n{json.dumps(normalized_pending, ensure_ascii=False, indent=2)}\n```\n"
        f"Original user input:\n{user_input}"
    )
    return [
        {
            "role": "system",
            "content": _build_refine_system_prompt(context)
            + "\noutput_rules: return exactly one JSON object, with no markdown fences, no commentary, and no extra text before or after."
            + "\nfield_rule: use pending_items exactly.",
        },
        {"role": "user", "content": user},
    ]


def build_requirement_patch_prompt(
    user_input: str,
    skill: dict,
    current_document: dict,
    pending_items: list[dict],
) -> list[dict]:
    normalized_pending = [_normalize_pending_item(field) for field in pending_items]
    context = PromptContext(
        skill_name=skill.get("skill", "unknown"),
        skill_spec=skill,
        current_document=None,
        pending_items=normalized_pending,
        conversation_history=[{"role": "user", "content": user_input}],
        similar_cases=[],
    )
    user = (
        "You are refining an already materialized requirement document.\n\n"
        f"Current document:\n```json\n{json.dumps(current_document, ensure_ascii=False, indent=2)}\n```\n"
        f"pending_items:\n```json\n{json.dumps(normalized_pending, ensure_ascii=False, indent=2)}\n```\n"
        f"Original user input:\n{user_input}"
    )
    return [
        {
            "role": "system",
            "content": _build_refine_system_prompt(context)
            + "\noutput_rules: return exactly one JSON object, with no markdown fences, no commentary, and no extra text before or after."
            + "\nfield_rule: use document_patch and pending_items exactly.",
        },
        {"role": "user", "content": user},
    ]


def build_atomic_action_plan_prompt(context: PromptContext, test_case: dict) -> list[dict]:
    if test_case is None:
        raise ValueError("test_case is required for atomic action planning")
    case_id = test_case.get("case_id")
    if not case_id:
        raise ValueError("test_case.case_id is required for atomic action planning")
    user = (
        "Generate a linear execution-plan draft from the current requirement draft and the selected test case.\n"
        "Only output the execution path; do not output device-level atomic actions.\n\n"
        f"case_id: {case_id}\n\n"
        f"current_document:\n```json\n{json.dumps(context.current_document.model_dump(), ensure_ascii=False, indent=2) if context.current_document else 'null'}\n```\n\n"
        f"test_case:\n```json\n{json.dumps(test_case, ensure_ascii=False, indent=2)}\n```\n\n"
        f"pending_items:\n```json\n{json.dumps([m.model_dump() for m in context.pending_items], ensure_ascii=False, indent=2)}\n```"
    )
    system = (
        "You are a structured execution-path planner.\n"
        "Task: generate one linear AtomicActionPlanDraft for the single provided test case.\n"
        "The returned case_id must match the provided test_case.case_id exactly.\n"
        "start_state must align with current_location preconditions, and entry_point must align with entry_path preconditions.\n"
        "preconditions are planning assumptions; do not require them to be verified inside the planner.\n"
        "Keep business and environment branches in branch_rules. Do not expand into a tree.\n"
        "If the target UI is not already the start_state, include explicit navigation in route_steps.\n"
        "Do not emit device coordinates, xpath, or atomic tap/swipe actions.\n"
        "route_steps.action must be a short click-style phrase, such as clicking an entry, button, card, tab, confirm action, back action, or wait action.\n"
        "route_steps.target must be a short UI noun phrase such as an entry, button, card, tab, dialog, page, or popup name.\n"
        "route_steps.expected must be a short expected-state phrase, such as success, dialog shown, payment started, or reward collected.\n"
        "fallback_steps must use the same short phrase rules as route_steps.\n"
        "Output only JSON."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _build_initial_extraction_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    target_schema = skill.get("target_schema", "RequirementDocument")
    question_order = skill.get("question_order", [])
    required_groups = skill.get("required_groups", [])
    field_strategy = skill.get("field_strategy", {})
    fields = skill.get("fields", [])
    requirement_schema = RequirementDraft.model_json_schema()
    requirement_schema.pop("title", None)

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
        "You are a structured requirement extractor.\n"
        "Task: materialize a complete requirement draft from the first response and keep the document usable as base context.\n"
        "The document field is mandatory and must be present in every response.\n"
        "The document field takes priority over pending_items: always return the best current draft in document first.\n"
        "Even when information is sparse, return a minimally populated RequirementDraft in document.\n"
        "Never omit document, never return pending_items-only output, and never replace document with notes.\n"
        "Always try to include 1 to 3 concrete test_cases in the first response when the input contains executable scenarios.\n"
        "Test cases should be scenario-based and should cover the most important positive flow and obvious negative or boundary flow.\n"
        "Do not invent information. Unknown content must be left blank or moved into pending_items.\n"
        "Return a full RequirementDraft document, not a patch.\n"
        "The first turn must include the document plus a small set of the most important pending_items.\n"
        "Keep pending_items focused on the highest-priority missing or ambiguous items only; do not flood the user.\n"
        "Use only the field name pending_items.\n"
        "Each pending_items entry must use path / status / reason / priority / source / quality / details / blocking_by.\n"
        "details should contain short evidence-like notes that explain why the item is ambiguous, conflicting, or underspecified.\n"
        "blocking_by must be a list of strings; do not collapse multiple blockers into a single string.\n"
        "quality must be one of clear / ambiguous / conflicting / underspecified.\n"
        "Use ambiguous when the field has multiple possible interpretations.\n"
        "Use conflicting when the input contains contradictory statements.\n"
        "Use underspecified when the input is too sparse to determine the field precisely.\n"
        "Use status only for workflow state: missing / provided / validated / blocked.\n"
        "If status is need_more_info, pending_items must be non-empty and should describe the highest-priority missing or unclear items.\n"
        "priority levels: critical / high / medium / low.\n\n"
        "RequirementDraft schema:\n"
        f"{json.dumps(requirement_schema, ensure_ascii=False, indent=2)}\n\n"
        "Test cases must include structured preconditions. If a scenario depends on current UI location or navigation entry, "
        "preconditions must explicitly state it. Do not assume the target screen is already open.\n"
        "Test case steps must stay at the scenario-path level. Do not emit device coordinates, xpath, or atomic tap/swipe actions. "
        "When a test path requires entering a feature from a specific screen, include that entry path as a precondition.\n\n"
        "Also extract an AtomicActionPlanDraft for each executable scenario. Keep it linear. Preserve environment and business branches "
        "in branch_rules, but do not expand them into a tree. AtomicActionPlanDraft must describe execution path only, not device-level primitives.\n"
        "Its route_steps must make explicit navigation when the start_state is not already the target UI.\n\n"
        f"skill: {context.skill_name}\n"
        f"target_schema: {target_schema}\n"
        f"question_order: {question_order}\n"
        f"required_groups: {required_groups}\n\n"
        "skill fields:\n"
        + "\n".join(schema_lines)
        + "\n\n"
        "field_strategy:\n"
        + "\n".join(strategy_lines)
        + "\n"
        + mapping_note
        + "\n\n"
        + _format_context_history(context)
        + _format_similar_cases(context.similar_cases)
        + "\nOutput only JSON."
    )


def _build_initial_extraction_user_prompt(context: PromptContext) -> str:
    current_document = ""
    if context.current_document is not None:
        current_document = (
            "Current structured document:\n"
            f"```json\n{json.dumps(context.current_document.model_dump(), ensure_ascii=False, indent=2)}\n```\n\n"
        )

    return (
        "Please extract a structured first-turn result based on the current skill and shared context.\n\n"
        + current_document
        + f"Latest user input:\n{_latest_user_input(context)}"
    )


def _build_validation_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    return (
        "You are a structured result validator.\n"
        "Check field types, enums, IDs, completeness, evidence linkage, and logical consistency.\n"
        "Output only JSON.\n\n"
        f"skill: {context.skill_name}\n"
        f"target_schema: {skill.get('target_schema', 'RequirementDocument')}"
    )


def _build_refine_system_prompt(context: PromptContext) -> str:
    skill = context.skill_spec
    return (
        "You are a structured requirement completer.\n"
        "Treat the current_document as the base state and return only an incremental patch.\n"
        "The document field is mandatory and must be present in every response.\n"
        "The document field takes priority over pending_items: always return the best current draft in document first.\n"
        "Never omit document. The document field must always be present, even if the patch is small.\n"
        "When the current input adds executable scenarios, try to extend test_cases with 1 to 3 concrete scenario-based cases.\n"
        "Do not rewrite the whole document or reset previously confirmed fields.\n"
        "If information is still missing, return pending_items for the remaining gaps.\n"
        "If a new value conflicts with an existing stable value, keep the conflict explicit instead of overwriting silently.\n\n"
        f"required_groups: {skill.get('required_groups', [])}\n"
        "mapping_rule: preserve SourceFact values; only derive DerivedLogic from grouped inputs.\n"
        "When a field is ambiguous, set the matching pending_items entry quality to ambiguous.\n"
        "When a field conflicts with existing content, set the matching pending_items entry quality to conflicting.\n"
        "When a field is still underspecified, set the matching pending_items entry quality to underspecified.\n"
        "output_rules: return exactly one JSON object, with no markdown fences, no commentary, and no extra text before or after.\n"
        "field_rule: use document_patch and pending_items exactly.\n"
        "document_patch should contain only the changed fields for this turn.\n"
        "pending_items item schema: {\"path\": string, \"status\": \"missing|provided|validated|blocked\", \"quality\": \"clear|ambiguous|conflicting|underspecified\", \"reason\": string, \"priority\": \"critical|high|medium|low\", \"source\": string, \"blocking_by\": array}; do not use field/name/suggested_question as top-level keys."
    )


def _format_context_history(context: PromptContext) -> str:
    if not context.conversation_history:
        return ""
    lines = ["Conversation history:"]
    for turn in context.conversation_history:
        lines.append(f"- {turn.role}: {turn.content}")
    return "\n".join(lines) + "\n"


def _format_similar_cases(similar_cases: list[dict]) -> str:
    if not similar_cases:
        return ""
    lines = ["Similar cases:"]
    for idx, case in enumerate(similar_cases[:3], 1):
        lines.append(f"- case {idx}: {case.get('text', '')[:500]}")
    return "\n".join(lines) + "\n"


def _latest_user_input(context: PromptContext) -> str:
    for turn in reversed(context.conversation_history):
        if turn.role == "user":
            return turn.content
    return ""


def _normalize_pending_item(field: dict) -> dict:
    if "path" in field and "reason" in field:
        return {
            "path": field["path"],
            "status": field.get("status", "missing"),
            "reason": field["reason"],
            "priority": field.get("priority", "high"),
            "source": field.get("source", "extraction"),
            "quality": field.get("quality", "clear"),
            "details": field.get("details", []),
            "blocking_by": field.get("blocking_by", []),
        }

    name = field.get("name", "unknown")
    reason = field.get("ask") or field.get("pitfall") or "Missing required field"
    priority = "high" if field.get("required", False) else "medium"
    return {
        "path": name,
        "status": field.get("status", "missing"),
        "reason": reason,
        "priority": priority,
        "source": field.get("source", "extraction"),
        "quality": field.get("quality", "clear"),
        "details": field.get("details", []),
        "blocking_by": field.get("blocking_by", []),
    }


def _tighten_object_schema(schema: dict) -> None:
    if not isinstance(schema, dict):
        return
    defs = schema.get("$defs", {})
    if isinstance(defs, dict):
        for def_schema in defs.values():
            if isinstance(def_schema, dict):
                _tighten_schema_node(def_schema)
    _tighten_schema_node(schema)


def _tighten_schema_node(node: dict) -> None:
    if not isinstance(node, dict):
        return
    properties = node.get("properties")
    if isinstance(properties, dict):
        required = node.setdefault("required", [])
        if isinstance(required, list):
            for key in properties:
                if key not in required:
                    required.append(key)
        for prop_schema in properties.values():
            if isinstance(prop_schema, dict):
                if prop_schema.get("type") == "array" and "minItems" not in prop_schema:
                    prop_schema["minItems"] = 0
                _tighten_schema_node(prop_schema)
    items = node.get("items")
    if isinstance(items, dict):
        _tighten_schema_node(items)
    any_of = node.get("anyOf")
    if isinstance(any_of, list):
        for option in any_of:
            if isinstance(option, dict):
                _tighten_schema_node(option)


__all__ = [
    "build_extraction_prompt",
    "build_extraction_prompt_legacy",
    "build_extraction_tool_spec",
    "build_suggestion_prompt",
    "build_requirement_patch_prompt",
    "build_requirement_patch_tool_spec",
    "build_atomic_action_plan_prompt",
    "build_atomic_action_plan_tool_spec",
    "build_suggestion_tool_spec",
    "build_backfill_test_cases_prompt",
    "build_backfill_test_cases_tool_spec",
    "build_refine_prompt",
    "build_validation_prompt",
]

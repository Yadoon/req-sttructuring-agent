"""Structured requirement schema for AI-generated test case pipelines."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FactType(str, Enum):
    feature = "feature"
    rule = "rule"
    constraint = "constraint"
    data = "data"
    ui = "ui"
    api = "api"
    version = "version"


class LogicType(str, Enum):
    condition = "condition"
    flow = "flow"
    mapping = "mapping"
    validation = "validation"
    exception = "exception"


class TestLevel(str, Enum):
    unit = "unit"
    api = "api"
    ui = "ui"
    integration = "integration"
    e2e = "e2e"


class Priority(str, Enum):
    p0 = "P0"
    p1 = "P1"
    p2 = "P2"


class TestType(str, Enum):
    positive = "positive"
    negative = "negative"
    boundary = "boundary"
    compatibility = "compatibility"
    regression = "regression"


class ActionType(str, Enum):
    click = "click"
    input = "input"
    select = "select"
    request = "request"
    assert_ = "assert"
    wait = "wait"
    navigate = "navigate"


class AssertionType(str, Enum):
    ui = "ui"
    api = "api"
    db = "db"
    state = "state"
    text = "text"
    style = "style"


class RouteStepKind(str, Enum):
    navigate = "navigate"
    click = "click"
    confirm = "confirm"
    wait = "wait"
    branch = "branch"
    retry = "retry"
    assert_ = "assert"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    location: str | None = None


class SourceFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: Annotated[str, Field(pattern=r"^F-\d{3,}$")]
    fact_type: FactType
    text: str = Field(min_length=1)
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    when: str = Field(min_length=1)
    then: str = Field(min_length=1)


class StateChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)


class DerivedLogic(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    logic_id: Annotated[str, Field(pattern=r"^L-\d{3,}$")]
    logic_type: LogicType
    name: str = Field(min_length=1)
    source_fact_ids: list[Annotated[str, Field(pattern=r"^F-\d{3,}$")]] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    state_changes: list[StateChange] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class TestStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    step_id: Annotated[str, Field(pattern=r"^S-\d{3,}$")]
    action_type: ActionType
    action: str = Field(min_length=1)
    target: str | None = None
    expected: str | None = None


class TestAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    assert_type: AssertionType
    target: str = Field(min_length=1)
    expected_value: str = Field(min_length=1)


class TestDataItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    name: str = Field(min_length=1)
    value: str | int | float | bool | list | dict | None


class TestDataItemDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    name: str = Field(min_length=1)
    value: str | int | float | bool | list | dict | None


class TestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    case_id: Annotated[str, Field(pattern=r"^TC-\d{3,}$")]
    title: str = Field(min_length=1)
    test_level: TestLevel
    priority: Priority
    type: TestType
    linked_logic_ids: list[Annotated[str, Field(pattern=r"^L-\d{3,}$")]] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    test_data: list[TestDataItem] = Field(default_factory=list)
    steps: list[TestStep] = Field(default_factory=list)
    assertions: list[TestAssertion] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class CoverageReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    covered_fact_ids: list[Annotated[str, Field(pattern=r"^F-\d{3,}$")]] = Field(default_factory=list)
    missing_fact_ids: list[Annotated[str, Field(pattern=r"^F-\d{3,}$")]] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)


class AuditIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: str = Field(pattern=r"^(low|medium|high)$")
    message: str = Field(min_length=1)
    related_ids: list[str] = Field(default_factory=list)


class AuditReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issues: list[AuditIssue] = Field(default_factory=list)


class EvidenceDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: str | None = None
    quote: str | None = None
    location: str | None = None


class ActivityInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    activity_type: str | None = None
    scope: str | None = None
    entry_point: str | None = None
    summary: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CheckinInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str | None = None
    trigger: str | None = None
    login_required: bool | None = None
    device_required: bool | None = None
    conditions: list[str] = Field(default_factory=list)


class TimeInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str | None = None
    end: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    timezone: str | None = None
    recurrence: str | None = None
    window_desc: str | None = None


class EligibilityInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_scope: str | None = None
    account_status: str | None = None
    region: str | None = None
    level_requirement: str | None = None
    other_constraints: list[str] = Field(default_factory=list)


class ParticipationInfoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str | None = None
    times_limit: str | None = None
    repeatable: bool | None = None
    notes: list[str] = Field(default_factory=list)


class ExceptionRuleDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str
    condition: str | None = None
    effect: str | None = None
    priority: str = "medium"


class DataRequirementsDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_fields: list[str] = Field(default_factory=list)
    optional_fields: list[str] = Field(default_factory=list)
    source_systems: list[str] = Field(default_factory=list)
    validation_notes: list[str] = Field(default_factory=list)


class PreconditionKind(str, Enum):
    current_location = "current_location"
    entry_path = "entry_path"
    account_state = "account_state"
    feature_state = "feature_state"
    environment_state = "environment_state"
    data_state = "data_state"
    permission_state = "permission_state"
    sdk_state = "sdk_state"


class PreconditionScope(str, Enum):
    test_case = "test_case"
    atomic_plan = "atomic_plan"
    step = "step"


class PreconditionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: PreconditionKind
    scope: PreconditionScope
    value: str = Field(min_length=1)
    must_be_true: bool = True
    blocking: bool = True
    priority: str = "high"
    notes: list[str] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _normalize_kind(cls, value):
        if value == "state":
            return PreconditionKind.account_state
        return value

    @field_validator("scope", mode="before")
    @classmethod
    def _normalize_scope(cls, value, info):
        if value is None:
            return PreconditionScope.test_case
        return value


class DraftMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = None
    requirement_id: str | None = None
    source_type: str | None = None
    source_uri: str | None = None
    language: str | None = None
    generated_at: str | None = None
    schema_source: str | None = None


class SourceFactDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str | None = None
    fact_type: str | None = None
    text: str = Field(min_length=1)
    evidence: list[EvidenceDraft] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RuleDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    when: str | None = None
    then: str | None = None


class StateChangeDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    field: str | None = None
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None


class DerivedLogicDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logic_id: str | None = None
    logic_type: str | None = None
    name: str = Field(min_length=1)
    source_fact_ids: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    rules: list[RuleDraft] = Field(default_factory=list)
    state_changes: list[StateChangeDraft] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class TestStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    kind: str
    scope: str = "test_case"
    action: str = Field(min_length=1)
    target: str | None = None
    expected: str | None = None
    must_be_true: bool = True
    blocking: bool = True
    priority: str = "high"
    notes: list[str] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _normalize_kind(cls, value, info):
        if value:
            return value
        expected = (info.data or {}).get("expected")
        target = (info.data or {}).get("target")
        action = (info.data or {}).get("action", "")
        if expected is not None:
            return "assert"
        if target is not None or action:
            return "click"
        return "click"


class TestAssertionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    kind: str
    scope: str = "test_case"
    target: str | None = None
    expected_value: str | None = None
    notes: list[str] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _normalize_kind(cls, value):
        if value:
            return value
        return "state"


class TestCaseDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    case_id: str | None = None
    title: str = Field(default="Auto-filled test case", min_length=1)
    test_level: str = Field(default="auto", min_length=1)
    priority: str = Field(default="P1", min_length=1)
    type: str = Field(default="unspecified", min_length=1)
    linked_logic_ids: list[str] = Field(default_factory=list)
    preconditions: list[PreconditionDraft] = Field(default_factory=list)
    test_data: list[TestDataItemDraft] = Field(default_factory=list)
    steps: list[TestStepDraft] = Field(default_factory=list)
    assertions: list[TestAssertionDraft] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    expected: str = Field(default="Auto-filled expected result", min_length=1)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RouteStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    step_id: str | None = None
    kind: RouteStepKind
    action: str = Field(min_length=1)
    target: str | None = None
    expected: str | None = None
    condition: str | None = None
    notes: list[str] = Field(default_factory=list)


class BranchRuleDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    when: str = Field(min_length=1)
    then: str = Field(min_length=1)
    reason: str | None = None


class AtomicActionPlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    plan_id: str | None = None
    case_id: str | None = None
    title: str = Field(min_length=1)
    start_state: str = Field(default="start", min_length=1)
    entry_point: str = Field(default="start", min_length=1)
    preconditions: list[PreconditionDraft] = Field(default_factory=list)
    route_steps: list[RouteStepDraft] = Field(default_factory=list)
    branch_rules: list[BranchRuleDraft] = Field(default_factory=list)
    fallback_steps: list[RouteStepDraft] = Field(default_factory=list)
    expected_outcomes: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RequirementDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="draft")
    metadata: DraftMetadata | None = None
    # 主业务事实与规则层。
    activity: ActivityInfoDraft | None = None
    checkin: CheckinInfoDraft | None = None
    time: TimeInfoDraft | None = None
    eligibility: EligibilityInfoDraft | None = None
    participation: ParticipationInfoDraft | None = None
    # 业务例外层，记录规则之外的特殊分支，不是覆盖结果。
    exception_rules: list[ExceptionRuleDraft] = Field(default_factory=list)
    data_requirements: DataRequirementsDraft | None = None
    source_facts: list[SourceFactDraft] = Field(default_factory=list)
    derived_logic: list[DerivedLogicDraft] = Field(default_factory=list)
    test_cases: list[TestCaseDraft] = Field(default_factory=list)
    atomic_action_plans: list[AtomicActionPlanDraft] = Field(default_factory=list)


class RequirementDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0")
    metadata: dict
    # 主事实与推导测试结构。
    source_facts: list[SourceFact] = Field(default_factory=list)
    derived_logic: list[DerivedLogic] = Field(default_factory=list)
    test_cases: list[TestCase] = Field(default_factory=list)
    # 覆盖与审计层，记录质量问题，不是业务事实本身。
    coverage: CoverageReport | None = None
    audit: AuditReport | None = None

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("schema_version cannot be empty")
        return value


def merge_requirement_draft(base: RequirementDraft | RequirementDocument | None, patch: dict[str, Any]) -> RequirementDraft:
    base_payload = base.model_dump() if base is not None else RequirementDraft().model_dump()
    merged = _merge_dicts(base_payload, _sanitize_draft_patch(patch))
    return RequirementDraft.model_validate(merged)


def _merge_dicts(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in patch.items():
        if value is None:
            continue
        if key in {"source_facts", "derived_logic", "test_cases", "atomic_action_plans"} and isinstance(value, list) and isinstance(merged.get(key), list):
            merged[key] = _merge_list_items(merged[key], value, key)
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def _merge_list_items(base_items: list[Any], patch_items: list[dict[str, Any]], list_key: str) -> list[Any]:
    identity_field = {
        "source_facts": "fact_id",
        "derived_logic": "logic_id",
        "test_cases": "case_id",
        "atomic_action_plans": "plan_id",
    }.get(list_key)
    if identity_field is None:
        return list(patch_items)

    merged = list(base_items)
    index_by_id = {}
    for idx, item in enumerate(base_items):
        if isinstance(item, dict) and item.get(identity_field):
            index_by_id[item[identity_field]] = idx

    for patch_item in patch_items:
        item_id = patch_item.get(identity_field)
        if item_id and item_id in index_by_id:
            idx = index_by_id[item_id]
            base_item = base_items[idx] if isinstance(base_items[idx], dict) else {}
            merged[idx] = _merge_dicts(base_item, patch_item)
        else:
            merged.append(patch_item)
    return merged


def _sanitize_draft_patch(patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        return {}

    allowed = {
        "schema_version",
        "metadata",
        "activity",
        "checkin",
        "time",
        "eligibility",
        "participation",
        "exception_rules",
        "data_requirements",
        "source_facts",
        "derived_logic",
        "test_cases",
        "atomic_action_plans",
    }
    sanitized: dict[str, Any] = {}
    for key, value in patch.items():
        if key not in allowed or value is None:
            continue
        if key == "activity" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, ActivityInfoDraft)
        elif key == "checkin" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, CheckinInfoDraft)
        elif key == "time" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, TimeInfoDraft)
        elif key == "eligibility" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, EligibilityInfoDraft)
        elif key == "participation" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, ParticipationInfoDraft)
        elif key == "data_requirements" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, DataRequirementsDraft)
        elif key == "source_facts" and isinstance(value, list):
            sanitized[key] = [_sanitize_model_patch(item, SourceFactDraft) for item in value if isinstance(item, dict)]
        elif key == "derived_logic" and isinstance(value, list):
            sanitized[key] = [_sanitize_model_patch(item, DerivedLogicDraft) for item in value if isinstance(item, dict)]
        elif key == "test_cases" and isinstance(value, list):
            sanitized[key] = [_sanitize_test_case_patch(item) for item in value if isinstance(item, dict)]
        elif key == "atomic_action_plans" and isinstance(value, list):
            sanitized[key] = [_sanitize_model_patch(item, AtomicActionPlanDraft) for item in value if isinstance(item, dict)]
        elif key == "metadata" and isinstance(value, dict):
            sanitized[key] = _sanitize_model_patch(value, DraftMetadata)
        else:
            sanitized[key] = value
    return sanitized


def _sanitize_test_case_patch(item: dict[str, Any]) -> dict[str, Any]:
    sanitized = _sanitize_model_patch(item, TestCaseDraft)
    if "preconditions" in sanitized and isinstance(sanitized["preconditions"], list):
        sanitized["preconditions"] = [_sanitize_precondition_patch(entry) for entry in sanitized["preconditions"] if isinstance(entry, dict)]
    if "steps" in sanitized and isinstance(sanitized["steps"], list):
        sanitized["steps"] = [_sanitize_test_step_patch(entry) for entry in sanitized["steps"] if isinstance(entry, dict)]
    if "assertions" in sanitized and isinstance(sanitized["assertions"], list):
        sanitized["assertions"] = [_sanitize_test_assertion_patch(entry) for entry in sanitized["assertions"] if isinstance(entry, dict)]
    return sanitized


def _sanitize_precondition_patch(item: dict[str, Any]) -> dict[str, Any]:
    allowed = {"kind", "scope", "value", "must_be_true", "blocking", "priority", "notes", "text", "name", "condition", "requirement"}
    sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
    if sanitized.get("kind") == "state":
        sanitized["kind"] = "account_state"
    if sanitized.get("kind") == "text":
        sanitized["kind"] = "account_state"
    sanitized.setdefault("scope", "test_case")
    if "value" not in sanitized:
        sanitized["value"] = sanitized.get("text") or sanitized.get("name") or sanitized.get("condition") or sanitized.get("requirement")
    sanitized.setdefault("must_be_true", True)
    sanitized.setdefault("blocking", True)
    sanitized.setdefault("priority", "high")
    sanitized.setdefault("notes", [])
    return sanitized


def _sanitize_test_step_patch(item: dict[str, Any]) -> dict[str, Any]:
    allowed = {"kind", "scope", "action", "target", "expected", "must_be_true", "blocking", "priority", "notes", "text", "name", "selector"}
    sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
    if not sanitized.get("kind"):
        sanitized["kind"] = "assert" if sanitized.get("expected") is not None else "click"
    sanitized.setdefault("scope", "test_case")
    if "action" not in sanitized:
        sanitized["action"] = sanitized.get("text") or sanitized.get("name")
    if "target" not in sanitized and sanitized.get("selector") is not None:
        sanitized["target"] = sanitized.get("selector")
    sanitized.setdefault("must_be_true", True)
    sanitized.setdefault("blocking", True)
    sanitized.setdefault("priority", "high")
    sanitized.setdefault("notes", [])
    return sanitized


def _sanitize_test_assertion_patch(item: dict[str, Any]) -> dict[str, Any]:
    allowed = {"kind", "scope", "target", "expected_value", "notes", "description", "field", "key", "operator", "expected"}
    sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
    if "kind" in sanitized and "assert_type" not in sanitized:
        sanitized["kind"] = sanitized["kind"]
    return sanitized


def _sanitize_model_patch(payload: dict[str, Any], model_cls: type[BaseModel]) -> dict[str, Any]:
    allowed_fields = set(model_cls.model_fields)
    return {key: value for key, value in payload.items() if key in allowed_fields and value is not None}

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict) -> dict:
        required = {"project_id", "requirement_id", "source_type", "source_uri", "language", "generated_at"}
        missing = sorted(required - set(value))
        if missing:
            raise ValueError(f"metadata missing required keys: {', '.join(missing)}")
        datetime.fromisoformat(value["generated_at"].replace("Z", "+00:00"))
        return value


__all__ = [
    "ActionType",
    "AtomicActionPlanDraft",
    "AssertionType",
    "ActivityInfoDraft",
    "AuditIssue",
    "AuditReport",
    "CheckinInfoDraft",
    "DataRequirementsDraft",
    "DerivedLogicDraft",
    "EvidenceDraft",
    "CoverageReport",
    "DraftMetadata",
    "EligibilityInfoDraft",
    "ExceptionRuleDraft",
    "DerivedLogic",
    "Evidence",
    "FactType",
    "PreconditionDraft",
    "PreconditionKind",
    "PreconditionScope",
    "LogicType",
    "Priority",
    "ParticipationInfoDraft",
    "RequirementDraft",
    "RequirementDocument",
    "RouteStepKind",
    "requirement_confirmation_details",
    "RouteStepDraft",
    "Rule",
    "RuleDraft",
    "BranchRuleDraft",
    "SourceFact",
    "SourceFactDraft",
    "StateChangeDraft",
    "StateChange",
    "TestAssertionDraft",
    "TestAssertion",
    "TestCaseDraft",
    "TestCase",
    "TestStepDraft",
    "TestDataItem",
    "TestLevel",
    "TimeInfoDraft",
    "TestStep",
    "TestType",
]


def materialize_requirement_document(document: RequirementDraft | RequirementDocument) -> RequirementDocument:
    if isinstance(document, RequirementDocument):
        return document

    payload = document.model_dump()
    source_facts = [_materialize_source_fact(item) for item in payload.get("source_facts", [])]
    derived_logic = [_materialize_derived_logic(item) for item in payload.get("derived_logic", [])]
    test_cases = [_materialize_test_case(item) for item in payload.get("test_cases", [])]
    normalized = {
        "schema_version": payload.get("schema_version", "1.0"),
        "metadata": payload.get("metadata"),
        "source_facts": source_facts,
        "derived_logic": derived_logic,
        "test_cases": test_cases,
        "coverage": payload.get("coverage"),
        "audit": payload.get("audit"),
    }
    return RequirementDocument.model_validate(normalized)


def _materialize_source_fact(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    normalized.pop("text", None)
    if "fact_id" not in normalized and "id" in normalized:
        normalized["fact_id"] = normalized.pop("id")
    if "fact_type" not in normalized and "type" in normalized:
        normalized["fact_type"] = normalized.pop("type")
    return normalized


def _materialize_derived_logic(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    if "logic_id" not in normalized and "id" in normalized:
        normalized["logic_id"] = normalized.pop("id")
    if "logic_type" not in normalized and "type" in normalized:
        normalized["logic_type"] = normalized.pop("type")
    return normalized


def _materialize_test_case(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    normalized.pop("expected", None)
    if normalized.get("title") == "Auto-filled test case":
        normalized.pop("title", None)
    if normalized.get("test_level") == "auto":
        normalized.pop("test_level", None)
    if normalized.get("priority") == "P1":
        normalized.pop("priority", None)
    if normalized.get("type") == "unspecified":
        normalized.pop("type", None)
    test_data = normalized.get("test_data", [])
    if isinstance(test_data, list):
        normalized["test_data"] = [_materialize_test_data_item(data) for data in test_data]
    preconditions = normalized.get("preconditions", [])
    if isinstance(preconditions, list):
        normalized["preconditions"] = [
            p.get("value", str(p)) if isinstance(p, dict) else str(p) for p in preconditions
        ]
    steps = normalized.get("steps", [])
    if isinstance(steps, list):
        normalized["steps"] = [_materialize_test_step(step) for step in steps]
    assertions = normalized.get("assertions", [])
    if isinstance(assertions, list):
        normalized["assertions"] = [_materialize_test_assertion(item) for item in assertions]
    if "case_id" not in normalized and "id" in normalized:
        normalized["case_id"] = normalized.pop("id")
    if "test_level" not in normalized and "level" in normalized:
        normalized["test_level"] = normalized.pop("level")
    if "priority" in normalized and isinstance(normalized["priority"], str):
        normalized["priority"] = normalized["priority"].upper()
    return normalized


def _materialize_test_data_item(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    if "name" not in normalized and "key" in normalized:
        normalized["name"] = normalized.pop("key")
    return normalized


def _materialize_test_step(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    normalized.pop("expected", None)
    normalized.pop("must_be_true", None)
    normalized.pop("blocking", None)
    normalized.pop("priority", None)
    normalized.pop("notes", None)
    if "action_type" not in normalized and "kind" in normalized:
        normalized["action_type"] = normalized.pop("kind")
    if "step_id" not in normalized and "id" in normalized:
        normalized["step_id"] = normalized.pop("id")
    return normalized


def _materialize_test_assertion(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    normalized = dict(item)
    normalized.pop("notes", None)
    if "assert_type" not in normalized and "kind" in normalized:
        kind = normalized.pop("kind")
        if kind == "state":
            normalized["assert_type"] = "state"
        elif kind == "ui":
            normalized["assert_type"] = "ui"
        elif kind == "api":
            normalized["assert_type"] = "api"
        else:
            normalized["assert_type"] = str(kind)
    return normalized


def requirement_confirmation_details(
    document: RequirementDraft | RequirementDocument | None,
) -> list[dict]:
    if document is None:
        return [{"path": "document", "message": "no document available to confirm"}]

    if isinstance(document, RequirementDocument):
        return []

    payload = document.model_dump(exclude_none=True)
    meaningful_sections = [
        "activity",
        "checkin",
        "time",
        "eligibility",
        "participation",
        "exception_rules",
        "data_requirements",
        "source_facts",
        "derived_logic",
        "test_cases",
    ]
    has_requirement_content = any(payload.get(section) for section in meaningful_sections)
    if has_requirement_content:
        return []

    return [
        {
            "path": "document",
            "message": "requirement draft has no confirmable requirement content",
        }
    ]

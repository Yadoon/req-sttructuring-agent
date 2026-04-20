"""LLM interaction protocol for structured requirement extraction."""

from __future__ import annotations

import re
import json
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from structuring.schema import RequirementDraft, RequirementDocument


class WorkflowStatus(str, Enum):
    need_more_info = "need_more_info"
    complete = "complete"
    invalid = "invalid"


class PriorityLevel(str, Enum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"


class PendingItemStatus(str, Enum):
    missing = "missing"
    provided = "provided"
    validated = "validated"
    blocked = "blocked"


class PendingItemQuality(str, Enum):
    clear = "clear"
    ambiguous = "ambiguous"
    conflicting = "conflicting"
    underspecified = "underspecified"


class PendingItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    status: PendingItemStatus = PendingItemStatus.missing
    reason: str = Field(min_length=1)
    priority: PriorityLevel = PriorityLevel.medium
    source: str = Field(default="extraction")
    quality: PendingItemQuality = PendingItemQuality.clear
    details: list[Any] = Field(default_factory=list)
    blocking_by: list[str] = Field(default_factory=list)
    current: str | None = None
    incoming: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_pending_item(cls, value):
        if not isinstance(value, dict):
            return value
        normalized = dict(value)
        blocking_by = normalized.get("blocking_by")
        if isinstance(blocking_by, str):
            normalized["blocking_by"] = [part.strip() for part in re.split(r"[、，,;；]+", blocking_by) if part.strip()]
        return normalized

    @field_validator("blocking_by", mode="before")
    @classmethod
    def _coerce_blocking_by(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            return [part.strip() for part in re.split(r"[、，,;；]+", value) if part.strip()]
        return value


class ValidationErrorItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ValidationWarningItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    document: RequirementDraft | RequirementDocument
    document_patch: dict[str, Any] = Field(default_factory=dict)
    raw_fields: dict[str, object] = Field(default_factory=dict)
    pending_items: list[PendingItem] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)
    raw_response: str | None = None
    parse_error: str | None = None

    @field_validator("pending_items", mode="before")
    @classmethod
    def _coerce_pending_items(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"path": item, "status": "missing", "reason": "Missing required field", "priority": "high"})
            else:
                if isinstance(item, dict) and "priority" not in item:
                    item = {**item, "priority": "high"}
                normalized.append(item)
        return normalized


class RequirementInitialResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    document: RequirementDraft
    pending_items: list[PendingItem] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)

    @field_validator("pending_items", mode="before")
    @classmethod
    def _coerce_pending_items(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"path": item, "status": "missing", "reason": "Missing required field", "priority": "high"})
            else:
                if isinstance(item, dict) and "priority" not in item:
                    item = {**item, "priority": "high"}
                normalized.append(item)
        return normalized


class DraftMetadataPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = None
    requirement_id: str | None = None
    source_type: str | None = None
    source_uri: str | None = None
    language: str | None = None
    generated_at: str | None = None
    schema_source: str | None = None


class ActivityInfoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    activity_type: str | None = None
    scope: str | None = None
    entry_point: str | None = None
    summary: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CheckinInfoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str | None = None
    trigger: str | None = None
    login_required: bool | None = None
    device_required: bool | None = None
    conditions: list[str] = Field(default_factory=list)


class TimeInfoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: str | None = None
    end: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    timezone: str | None = None
    recurrence: str | None = None
    window_desc: str | None = None


class EligibilityInfoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_scope: str | None = None
    account_status: str | None = None
    region: str | None = None
    level_requirement: str | None = None
    other_constraints: list[str] = Field(default_factory=list)


class ParticipationInfoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str | None = None
    times_limit: str | None = None
    repeatable: bool | None = None
    notes: list[str] = Field(default_factory=list)


class ExceptionRulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str | None = None
    condition: str | None = None
    effect: str | None = None
    priority: str | None = None


class DataRequirementsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_fields: list[str] = Field(default_factory=list)
    optional_fields: list[str] = Field(default_factory=list)
    source_systems: list[str] = Field(default_factory=list)
    validation_notes: list[str] = Field(default_factory=list)


class EvidenceDraftPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: str | None = None
    quote: str | None = None
    location: str | None = None


class SourceFactPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str | None = None
    fact_type: str | None = None
    text: str | None = None
    evidence: list[EvidenceDraftPatch] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    when: str | None = None
    then: str | None = None


class StateChangePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    field: str | None = None
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None


class DerivedLogicPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    logic_id: str | None = None
    logic_type: str | None = None
    name: str | None = None
    source_fact_ids: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    rules: list[RulePatch] = Field(default_factory=list)
    state_changes: list[StateChangePatch] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class TestDataItemPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    name: str | None = None
    value: str | int | float | bool | list | dict | None = None


class PreconditionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str | None = None
    scope: str | None = None
    value: str | None = None
    must_be_true: bool | None = None
    blocking: bool | None = None
    priority: str | None = None
    notes: list[str] = Field(default_factory=list)


class TestStepPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    kind: str | None = None
    scope: str | None = None
    action: str | None = None
    target: str | None = None
    expected: str | None = None
    must_be_true: bool | None = None
    blocking: bool | None = None
    priority: str | None = None
    notes: list[str] = Field(default_factory=list)


class TestAssertionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    kind: str | None = None
    scope: str | None = None
    target: str | None = None
    expected_value: str | None = None
    notes: list[str] = Field(default_factory=list)


class TestCasePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    case_id: str | None = None
    title: str | None = None
    test_level: str | None = None
    priority: str | None = None
    type: str | None = None
    linked_logic_ids: list[str] = Field(default_factory=list)
    preconditions: list[PreconditionPatch] = Field(default_factory=list)
    test_data: list[TestDataItemPatch] = Field(default_factory=list)
    steps: list[TestStepPatch] = Field(default_factory=list)
    assertions: list[TestAssertionPatch] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    expected: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RouteStepPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    step_id: str | None = None
    kind: str | None = None
    action: str | None = None
    target: str | None = None
    expected: str | None = None
    condition: str | None = None
    notes: list[str] = Field(default_factory=list)


class BranchRulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    when: str | None = None
    then: str | None = None
    reason: str | None = None


class AtomicActionPlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    __test__ = False

    plan_id: str | None = None
    case_id: str | None = None
    title: str | None = None
    start_state: str | None = None
    entry_point: str | None = None
    preconditions: list[PreconditionPatch] = Field(default_factory=list)
    route_steps: list[RouteStepPatch] = Field(default_factory=list)
    branch_rules: list[BranchRulePatch] = Field(default_factory=list)
    fallback_steps: list[RouteStepPatch] = Field(default_factory=list)
    expected_outcomes: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RequirementDraftPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str | None = None
    metadata: DraftMetadataPatch | None = None
    activity: ActivityInfoPatch | None = None
    checkin: CheckinInfoPatch | None = None
    time: TimeInfoPatch | None = None
    eligibility: EligibilityInfoPatch | None = None
    participation: ParticipationInfoPatch | None = None
    exception_rules: list[ExceptionRulePatch] = Field(default_factory=list)
    data_requirements: DataRequirementsPatch | None = None
    source_facts: list[SourceFactPatch] = Field(default_factory=list)
    derived_logic: list[DerivedLogicPatch] = Field(default_factory=list)
    test_cases: list[TestCasePatch] = Field(default_factory=list)
    atomic_action_plans: list[AtomicActionPlanPatch] = Field(default_factory=list)


class RequirementPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    document_patch: RequirementDraftPatch = Field(default_factory=RequirementDraftPatch)
    pending_items: list[PendingItem] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("pending_items", mode="before")
    @classmethod
    def _coerce_pending_items(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"path": item, "status": "missing", "reason": "Missing required field", "priority": "high"})
            else:
                if isinstance(item, dict) and "priority" not in item:
                    item = {**item, "priority": "high"}
                normalized.append(item)
        return normalized


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    errors: list[ValidationErrorItem] = Field(default_factory=list)
    warnings: list[ValidationWarningItem] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Annotated[str, Field(pattern=r"^(user|assistant|system)$")]
    content: str = Field(min_length=1)


class PromptContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_name: str = Field(min_length=1)
    skill_spec: dict
    current_document: RequirementDraft | RequirementDocument | None = None
    pending_items: list[PendingItem] = Field(default_factory=list)
    conversation_history: list[ConversationTurn] = Field(default_factory=list)
    similar_cases: list[dict] = Field(default_factory=list)


__all__ = [
    "ConversationTurn",
    "ExtractionResult",
    "RequirementInitialResult",
    "PriorityLevel",
    "PendingItem",
    "PendingItemStatus",
    "PendingItemQuality",
    "PromptContext",
    "RequirementPatch",
    "ValidationErrorItem",
    "ValidationResult",
    "ValidationWarningItem",
    "WorkflowStatus",
]

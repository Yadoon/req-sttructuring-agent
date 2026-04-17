"""LLM interaction protocol for structured requirement extraction."""

from __future__ import annotations

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from structuring.schema import RequirementDraft, RequirementDocument


class WorkflowStatus(str, Enum):
    need_more_info = "need_more_info"
    complete = "complete"
    invalid = "invalid"


class PriorityLevel(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class PendingItemStatus(str, Enum):
    missing = "missing"
    provided = "provided"
    validated = "validated"
    blocked = "blocked"


class MissingField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    priority: PriorityLevel = PriorityLevel.high


class PendingItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    status: PendingItemStatus = PendingItemStatus.missing
    reason: str = Field(min_length=1)
    priority: PriorityLevel = PriorityLevel.medium
    source: str = Field(default="extraction")
    blocking_by: list[str] = Field(default_factory=list)


class QuestionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1)
    question: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    priority: PriorityLevel = PriorityLevel.medium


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
    raw_fields: dict[str, object] = Field(default_factory=dict)
    missing_fields: list[MissingField] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)
    raw_response: str | None = None
    parse_error: str | None = None

    @field_validator("missing_fields", mode="before")
    @classmethod
    def _coerce_missing_fields(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"path": item, "reason": "Missing required field", "priority": "high"})
            else:
                normalized.append(item)
        return normalized


class QuestionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    questions: list[QuestionItem] = Field(default_factory=list)
    missing_fields: list[MissingField] = Field(default_factory=list)

    @field_validator("missing_fields", mode="before")
    @classmethod
    def _coerce_missing_fields(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append({"path": item, "reason": "Missing required field", "priority": "high"})
            else:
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
    missing_fields: list[MissingField] = Field(default_factory=list)
    conversation_history: list[ConversationTurn] = Field(default_factory=list)
    similar_cases: list[dict] = Field(default_factory=list)


__all__ = [
    "ConversationTurn",
    "ExtractionResult",
    "MissingField",
    "PriorityLevel",
    "PendingItem",
    "PendingItemStatus",
    "PromptContext",
    "QuestionItem",
    "QuestionPlan",
    "ValidationErrorItem",
    "ValidationResult",
    "ValidationWarningItem",
    "WorkflowStatus",
]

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


class RequirementPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: WorkflowStatus
    document_patch: dict[str, Any] = Field(default_factory=dict)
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

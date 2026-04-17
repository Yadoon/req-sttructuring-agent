"""Structured requirement schema for AI-generated test case pipelines."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated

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

    step_id: Annotated[str, Field(pattern=r"^S-\d{3,}$")]
    action_type: ActionType
    action: str = Field(min_length=1)
    target: str | None = None
    expected: str | None = None


class TestAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assert_type: AssertionType
    target: str = Field(min_length=1)
    expected_value: str = Field(min_length=1)


class TestDataItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    value: str | int | float | bool | list | dict | None


class TestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class RequirementDraft(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str = Field(default="draft")
    activity: dict | None = None
    checkin: dict | None = None
    time: dict | None = None
    eligibility: dict | None = None
    participation: dict | None = None
    exception_rules: list[dict] = Field(default_factory=list)
    data_requirements: dict | None = None
    source_facts: list[dict] = Field(default_factory=list)
    derived_logic: list[dict] = Field(default_factory=list)
    test_cases: list[dict] = Field(default_factory=list)


class RequirementDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0")
    metadata: dict
    source_facts: list[SourceFact] = Field(default_factory=list)
    derived_logic: list[DerivedLogic] = Field(default_factory=list)
    test_cases: list[TestCase] = Field(default_factory=list)
    coverage: CoverageReport | None = None
    audit: AuditReport | None = None

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("schema_version cannot be empty")
        return value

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
    "AssertionType",
    "AuditIssue",
    "AuditReport",
    "CoverageReport",
    "DerivedLogic",
    "Evidence",
    "FactType",
    "LogicType",
    "Priority",
    "RequirementDraft",
    "RequirementDocument",
    "requirement_confirmation_details",
    "Rule",
    "SourceFact",
    "StateChange",
    "TestAssertion",
    "TestCase",
    "TestDataItem",
    "TestLevel",
    "TestStep",
    "TestType",
]


def materialize_requirement_document(document: RequirementDraft | RequirementDocument) -> RequirementDocument:
    if isinstance(document, RequirementDocument):
        return document

    payload = document.model_dump()
    normalized = {
        "schema_version": payload.get("schema_version", "1.0"),
        "metadata": payload.get("metadata"),
        "source_facts": payload.get("source_facts", []),
        "derived_logic": payload.get("derived_logic", []),
        "test_cases": payload.get("test_cases", []),
        "coverage": payload.get("coverage"),
        "audit": payload.get("audit"),
    }
    return RequirementDocument.model_validate(normalized)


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

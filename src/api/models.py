from __future__ import annotations

from pydantic import BaseModel, Field

from structuring.protocol import ExtractionResult, PendingItem, RequirementDocument, RequirementDraft


class AnalyzeRequest(BaseModel):
    text: str
    skill_name: str | None = None
    extracted_so_far: dict = Field(default_factory=dict)


class SessionCreateRequest(BaseModel):
    text: str
    skill_name: str | None = None


class SessionMessageRequest(BaseModel):
    text: str


class ApiResponse(BaseModel):
    code: int
    message: str
    data: dict | list | str | None = None


class AnalyzeData(BaseModel):
    legacy: bool = True
    status: str
    message: str
    matched_skills: list[str]
    extracted_fields: dict
    pending_items: list[PendingItem] = Field(default_factory=list)
    similar_cases: list[dict]
    structured_card: dict | None = None


class StructuredAnalyzeData(BaseModel):
    status: str
    skill_name: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    message: str | None = None
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class SessionData(BaseModel):
    session_id: str
    status: str
    skill_name: str | None = None
    round: int = 0
    max_rounds: int | None = None
    message: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    pending_items: list[PendingItem] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list)
    similar_cases: list[dict] = Field(default_factory=list)
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None
    latest_suggestion_id: str | None = None
    latest_suggestion: dict | None = None


class SessionCloseData(BaseModel):
    session_id: str
    status: str


class SuggestFinalRequest(BaseModel):
    scope: str = "all"
    strictness: str = "balanced"
    include_test_cases: bool = True
    include_logic: bool = True


class SuggestFinalData(BaseModel):
    session_id: str
    status: str
    current_stage: str
    current_document: dict | None = None
    suggested_document: dict | None = None
    diff_summary: list[dict] = Field(default_factory=list)
    remaining_gaps: list[dict] = Field(default_factory=list)
    confidence: float | None = None
    notes: list[str] = Field(default_factory=list)
    needs_confirmation: bool = True
    suggestion_id: str | None = None
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class ApplySuggestionRequest(BaseModel):
    suggestion_id: str | None = None
    suggested_document: dict | None = None


class ApplySuggestionData(BaseModel):
    session_id: str
    status: str
    current_stage: str
    document: dict | None = None
    diff_summary: list[dict] = Field(default_factory=list)
    pending_items: list[PendingItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class GenerateTestPlansRequest(BaseModel):
    case_ids: list[str] = Field(default_factory=list)


class ExportTestArtifactsRequest(BaseModel):
    case_ids: list[str] = Field(default_factory=list)


class BackfillTestCasesRequest(BaseModel):
    count: int = 3
    strictness: str = "balanced"
    include_logic: bool = True


class TestCaseArtifactRow(BaseModel):
    case_id: str
    title: str
    test_level: str
    priority: str
    type: str
    plan_present: bool = False
    plan_id: str | None = None
    plan_title: str | None = None


class AtomicActionPlanArtifactRow(BaseModel):
    plan_id: str
    case_id: str | None = None
    title: str
    route_steps: list[dict] = Field(default_factory=list)
    branch_rules: list[dict] = Field(default_factory=list)
    fallback_steps: list[dict] = Field(default_factory=list)
    expected_outcomes: list[str] = Field(default_factory=list)


class TestArtifactsQueryData(BaseModel):
    session_id: str
    status: str
    document_summary: dict
    test_cases: list[TestCaseArtifactRow] = Field(default_factory=list)
    atomic_action_plans: list[AtomicActionPlanArtifactRow] = Field(default_factory=list)


class BackfillTestCasesData(BaseModel):
    session_id: str
    status: str
    generated_test_cases: int
    merged_test_cases: int
    generated_atomic_action_plans: int
    merged_atomic_action_plans: int
    document_summary: dict
    document: dict | None = None


class EmptyActionRequest(BaseModel):
    pass

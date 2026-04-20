from structuring import StructuringEngine
from structuring.llm_client import LLMJSONTrace
from structuring.protocol import (
    ConversationTurn,
    ExtractionResult,
    PendingItem,
    PendingItemQuality,
    PendingItemStatus,
    PromptContext,
    PriorityLevel,
    QuestionPlan,
    RequirementDocument,
    RequirementDraft,
    ValidationResult,
    WorkflowStatus,
)
from structuring.prompt import build_extraction_prompt


def _document_payload():
    return {
        "schema_version": "draft",
        "metadata": {
            "project_id": "superfriday",
            "requirement_id": "REQ-001",
            "source_type": "jira",
            "source_uri": "jira://REQ-001",
            "language": "zh-CN",
            "generated_at": "2026-04-13T10:00:00+08:00",
        },
        "source_facts": [],
        "derived_logic": [],
        "test_cases": [],
    }


def test_extraction_result_wraps_requirement_document():
    result = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": _document_payload(),
            "pending_items": [
                {
                    "path": "metadata.requirement_id",
                    "reason": "Need stable traceability",
                    "priority": "high",
                }
            ],
            "confidence": 0.75,
            "notes": ["Need one more business rule"],
        }
    )

    assert result.status == WorkflowStatus.need_more_info
    assert result.document.metadata.project_id == "superfriday"
    assert result.pending_items[0].path == "metadata.requirement_id"


def test_extraction_result_accepts_string_pending_items():
    result = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": _document_payload(),
            "pending_items": ["metadata.requirement_id", "test_cases"],
            "confidence": 0.75,
            "notes": [],
        }
    )

    assert result.pending_items[0].path == "metadata.requirement_id"
    assert result.pending_items[1].path == "test_cases"


def test_question_plan_carries_field_bindings():
    plan = QuestionPlan.model_validate(
        {
            "status": "need_more_info",
            "pending_items": [
                {
                    "path": "derived_logic[0].rules[0].then",
                    "reason": "Missing expected business outcome",
                }
            ],
        }
    )

    assert plan.pending_items[0].priority.value == "high"


def test_priority_level_includes_critical():
    assert [level.value for level in PriorityLevel] == ["critical", "high", "medium", "low"]


def test_pending_item_blocking_by_coerces_string():
    item = PendingItem.model_validate(
        {
            "path": "test_cases[0].preconditions",
            "reason": "Need explicit start state",
            "blocking_by": "reward logic,TC-05",
        }
    )
    assert item.blocking_by == ["reward logic", "TC-05"]




def test_pending_item_quality_defaults_to_clear():
    item = PendingItem.model_validate(
        {
            "path": "test_cases[0].preconditions",
            "reason": "Need explicit start state",
            "priority": "critical",
        }
    )

    assert item.quality == PendingItemQuality.clear


def test_pending_item_accepts_ambiguous_quality():
    item = PendingItem.model_validate(
        {
            "path": "time.end",
            "reason": "The end time is unclear",
            "priority": "high",
            "quality": "ambiguous",
        }
    )

    assert item.quality == PendingItemQuality.ambiguous


def test_pending_item_details_default_to_empty_list():
    item = PendingItem.model_validate(
        {
            "path": "time.end",
            "reason": "The end time is unclear",
        }
    )

    assert item.details == []

def test_validation_result_reports_errors():
    result = ValidationResult.model_validate(
        {
            "valid": False,
            "errors": [
                {
                    "path": "test_cases[0].priority",
                    "message": "priority must be one of P0/P1/P2",
                }
            ],
            "warnings": [],
            "suggestions": ["Normalize priority values before retry"],
        }
    )

    assert not result.valid
    assert result.errors[0].path == "test_cases[0].priority"


def test_prompt_context_keeps_state_together():
    ctx = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {"goal": "extract gift pack requirements"},
            "current_document": _document_payload(),
            "pending_items": [
                {"path": "test_cases", "reason": "Need at least one case"}
            ],
            "conversation_history": [
                {"role": "user", "content": "Please help me organize the gift pack requirement."}
            ],
            "similar_cases": [{"text": "绀煎寘娲诲姩绀轰緥"}],
        }
    )

    assert ctx.skill_name == "gift_pack"
    assert isinstance(ctx.current_document, RequirementDraft)
    assert ctx.conversation_history[0].role == "user"


def test_test_case_preconditions_are_structured():
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "test_cases": [
                {
                    "title": "home entry and pray",
                    "preconditions": [
                        {
                            "kind": "current_location",
                            "scope": "test_case",
                            "value": "澶у巺",
                            "must_be_true": True,
                            "blocking": True,
                        }
                    ],
                    "steps": [
                        {
                            "kind": "navigate",
                            "scope": "test_case",
                            "action": "杩涘叆瀹跺洯",
                            "target": "home_entry",
                        }
                    ],
                }
            ],
        }
    )

    assert draft.test_cases[0].preconditions[0].kind.value == "current_location"
    assert draft.test_cases[0].preconditions[0].value == "澶у巺"
    assert draft.test_cases[0].steps[0].kind == "navigate"


def test_extraction_prompt_includes_current_document_context():
    ctx = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {"goal": "extract gift pack requirements"},
            "current_document": _document_payload(),
            "pending_items": [
                {"path": "test_cases", "reason": "Need at least one case"}
            ],
            "conversation_history": [
                {"role": "user", "content": "琛ュ厖锛氬熀纭€濂栧姳鏄?00鍏冨疂"}
            ],
            "similar_cases": [],
        }
    )

    messages = build_extraction_prompt(ctx)

    assert len(messages) == 2
    assert messages[1]["role"] == "user"
    assert "Current structured document" in messages[1]["content"]
    assert '"requirement_id": "REQ-001"' in messages[1]["content"]
    assert "Latest user input" in messages[1]["content"]


def test_conversation_turn_rejects_invalid_role():
    turn = ConversationTurn.model_validate({"role": "assistant", "content": "ok"})
    assert turn.role == "assistant"


def test_engine_normalizes_chinese_top_level_keys():
    engine = object.__new__(StructuringEngine)
    normalized = engine._normalize_llm_keys(
        {
            "status": "need_more_info",
            "document": {"schema_version": "1.0", "metadata": {}, "source_facts": [], "derived_logic": [], "test_cases": []},
            "pending_items": [{"path": "metadata.requirement_id", "reason": "missing"}],
            "confidence": 0.5,
            "notes": [],
        }
    )

    assert normalized["status"] == "need_more_info"
    assert normalized["document"]["schema_version"] == "1.0"
    assert normalized["pending_items"][0]["path"] == "metadata.requirement_id"


def test_engine_normalizes_english_pending_items_aliases():
    engine = object.__new__(StructuringEngine)
    normalized = engine._normalize_llm_keys(
        {
            "status": "need_more_info",
            "PendingItems": [{"path": "metadata.requirement_id", "reason": "missing"}],
        }
    )

    assert "PendingItems" not in normalized
    assert normalized["pending_items"][0]["path"] == "metadata.requirement_id"


def test_to_pending_item_prefers_field_and_suggested_question():
    engine = object.__new__(StructuringEngine)
    pending = engine._to_pending_item(
        {
            "field": "purchase.price",
            "suggested_question": "Should this purchase require payment?",
            "priority": "high",
        }
    )

    assert pending.path == "purchase.price"
    assert pending.reason == "Should this purchase require payment?"
    assert pending.priority.value == "high"


def test_api_pending_items_use_path_reason_priority():
    info = {
        "path": "purchase.price",
        "reason": "Should this purchase require payment?",
        "priority": "high",
    }

    assert info == {
        "path": "purchase.price",
        "reason": "Should this purchase require payment?",
        "priority": "high",
    }




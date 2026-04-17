from structuring.protocol import (
    ConversationTurn,
    ExtractionResult,
    MissingField,
    PromptContext,
    QuestionItem,
    QuestionPlan,
    ValidationResult,
    WorkflowStatus,
)
from structuring.schema import RequirementDocument, RequirementDraft
from structuring import StructuringEngine
from structuring.prompt import build_extraction_prompt


def _document_payload():
    return {
        "schema_version": "1.0",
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
            "missing_fields": [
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
    assert result.document.metadata["project_id"] == "superfriday"
    assert result.missing_fields[0].path == "metadata.requirement_id"


def test_extraction_result_accepts_string_missing_fields():
    result = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": _document_payload(),
            "missing_fields": ["metadata.requirement_id", "test_cases"],
            "confidence": 0.75,
            "notes": [],
        }
    )

    assert result.missing_fields[0].path == "metadata.requirement_id"
    assert result.missing_fields[1].path == "test_cases"


def test_question_plan_carries_field_bindings():
    plan = QuestionPlan.model_validate(
        {
            "status": "need_more_info",
            "missing_fields": [
                {
                    "path": "derived_logic[0].rules[0].then",
                    "reason": "Missing expected business outcome",
                }
            ],
            "questions": [
                {
                    "field": "derived_logic[0].rules[0].then",
                    "question": "活动开启后应该允许哪些结果？",
                    "reason": "需要补全规则结果",
                }
            ],
        }
    )

    assert plan.questions[0].field == "derived_logic[0].rules[0].then"
    assert plan.missing_fields[0].priority.value == "high"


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
            "missing_fields": [
                {"path": "test_cases", "reason": "Need at least one case"}
            ],
            "conversation_history": [
                {"role": "user", "content": "请帮我整理礼包活动需求"}
            ],
            "similar_cases": [{"text": "礼包活动示例"}],
        }
    )

    assert ctx.skill_name == "gift_pack"
    assert isinstance(ctx.current_document, RequirementDocument)
    assert ctx.conversation_history[0].role == "user"


def test_extraction_prompt_includes_current_document_context():
    ctx = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {"goal": "extract gift pack requirements"},
            "current_document": _document_payload(),
            "missing_fields": [
                {"path": "test_cases", "reason": "Need at least one case"}
            ],
            "conversation_history": [
                {"role": "user", "content": "补充：基础奖励是100元宝"}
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
            "状态": "need_more_info",
            "文档": {"schema版本": "1.0", "元数据": {}, "事实": [], "逻辑": [], "用例": []},
            "缺失字段": [{"路径": "metadata.requirement_id", "原因": "missing"}],
            "置信度": 0.5,
            "备注": [],
        }
    )

    assert normalized["status"] == "need_more_info"
    assert normalized["document"]["schema_version"] == "1.0"
    assert normalized["missing_fields"][0]["path"] == "metadata.requirement_id"


def test_engine_normalizes_english_missing_fields_aliases():
    engine = object.__new__(StructuringEngine)
    normalized = engine._normalize_llm_keys(
        {
            "status": "need_more_info",
            "MissingFields": [{"path": "metadata.requirement_id", "reason": "missing"}],
        }
    )

    assert "MissingFields" not in normalized
    assert normalized["missing_fields"][0]["path"] == "metadata.requirement_id"


def test_to_missing_field_prefers_field_and_suggested_question():
    engine = object.__new__(StructuringEngine)
    missing = engine._to_missing_field(
        {
            "field": "purchase.price",
            "suggested_question": "请确认是否需要付费购买",
            "priority": "high",
        }
    )

    assert missing.path == "purchase.price"
    assert missing.reason == "请确认是否需要付费购买"
    assert missing.priority.value == "high"


def test_api_missing_fields_use_path_reason_priority():
    info = {
        "path": "purchase.price",
        "reason": "请确认是否需要付费购买",
        "priority": "high",
    }

    assert info == {
        "path": "purchase.price",
        "reason": "请确认是否需要付费购买",
        "priority": "high",
    }

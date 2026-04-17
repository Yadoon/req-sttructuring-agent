from structuring import StructuringEngine
from structuring.protocol import ExtractionResult, PromptContext
from structuring.schema import RequirementDraft


def test_complete_payload_with_draft_test_cases_is_downgraded():
    engine = object.__new__(StructuringEngine)
    context = PromptContext.model_validate(
        {
            "skill_name": "generic",
            "skill_spec": {},
            "current_document": None,
            "missing_fields": [],
            "conversation_history": [{"role": "user", "content": "签到活动"}],
            "similar_cases": [],
        }
    )

    normalized = engine._normalize_extraction_payload(
        context,
        {
            "status": "complete",
            "document": {
                "schema_version": "1.0",
                "metadata": {
                    "project_id": "checkin",
                    "requirement_id": "REQ-001",
                    "source_type": "manual",
                    "source_uri": "",
                    "language": "zh-CN",
                    "generated_at": "2026-04-13T10:00:00+08:00",
                },
                "source_facts": [],
                "derived_logic": [],
                "test_cases": [
                    {
                        "id": "TC-015",
                        "group": "入口",
                        "scenario": "从活动中心入口进入签到",
                        "expected": "三个入口均可正常进入活动页，签到功能正常",
                    }
                ],
            },
            "missing_fields": [],
            "confidence": 0.62,
            "notes": [],
        },
    )

    assert normalized["status"] != "complete"
    assert isinstance(ExtractionResult.model_validate(normalized).document, RequirementDraft)

from structuring import StructuringEngine
from structuring.protocol import PromptContext


def test_pending_document_gets_draft_shape():
    engine = object.__new__(StructuringEngine)
    context = PromptContext.model_validate(
        {
            "skill_name": "generic",
            "skill_spec": {},
            "current_document": None,
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "活动"}],
            "similar_cases": [],
        }
    )

    normalized = engine._normalize_extraction_payload(context, {"status": "need_more_info", "confidence": 0.5})

    assert normalized["document"]["schema_version"] == "draft"
    assert "metadata" in normalized["document"]

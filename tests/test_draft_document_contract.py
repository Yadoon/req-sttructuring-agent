from api.server import SessionResponse, StructuredAnalyzeResponse


def test_structured_analyze_response_accepts_draft_document():
    payload = {
        "status": "need_more_info",
        "skill_name": "generic",
        "document": {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [{"id": "SF-01", "content": "活动名称：每月签到礼包"}],
            "derived_logic": [],
            "test_cases": [],
        },
    }

    response = StructuredAnalyzeResponse.model_validate(payload)

    assert response.document is not None
    assert getattr(response.document, "schema_version", None) == "draft"


def test_session_response_accepts_draft_document():
    payload = {
        "session_id": "sess-001",
        "status": "draft_requirement",
        "round": 1,
        "document": {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [{"id": "SF-01", "content": "活动名称：每月签到礼包"}],
            "derived_logic": [],
            "test_cases": [],
        },
        "pending_items": [],
        "history": [],
        "similar_cases": [],
    }

    response = SessionResponse.model_validate(payload)

    assert response.document is not None
    assert getattr(response.document, "schema_version", None) == "draft"

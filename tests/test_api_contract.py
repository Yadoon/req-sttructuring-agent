from fastapi.testclient import TestClient

from api.server import ApiResponse, app, engine, session_store


client = TestClient(app)


def test_api_response_model_accepts_envelope_shape():
    payload = {
        "code": 0,
        "message": "ok",
        "data": {
            "legacy": True,
            "status": "need_more_info",
            "matched_skills": ["signup"],
            "extracted_fields": {},
            "pending_items": [],
            "similar_cases": [],
        },
    }

    resp = ApiResponse.model_validate(payload)

    assert resp.code == 0
    assert resp.message == "ok"
    assert resp.data["status"] == "need_more_info"


def test_session_get_uses_api_envelope():
    resp = client.get("/sessions/does-not-exist")

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Session 'does-not-exist' not found"


def test_success_responses_are_wrapped_in_api_envelope():
    from tests.test_session_confirmation_api import _StubConversation

    session_store.clear()
    session_store["sess_contract"] = _StubConversation()

    resp = client.get("/sessions/sess_contract")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["code"] == 0
    assert payload["message"] == "ok"
    assert payload["data"]["session_id"] == "sess_contract"


def test_suggest_final_uses_api_envelope():
    from tests.test_session_confirmation_api import _StubConversation

    session_store.clear()
    convo = _StubConversation()
    convo._coordinator.context.latest_suggestion = None
    convo._coordinator.context.latest_suggestion_id = None
    session_store["sess_suggest_contract"] = convo

    original = engine.suggest_final
    try:
        engine.suggest_final = lambda **_kwargs: {
            "status": "suggested",
            "current_stage": "draft_requirement",
            "current_document": {"schema_version": "draft"},
            "suggested_document": {"schema_version": "1.0"},
            "diff_summary": [],
            "remaining_gaps": [],
            "confidence": 0.9,
            "notes": [],
            "needs_confirmation": True,
            "suggestion_id": "sug_demo",
            "llm_raw_response": "{}",
            "llm_parse_error": None,
        }

        resp = client.post("/sessions/sess_suggest_contract/suggest-final")

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["suggestion_id"] == "sug_demo"
        assert payload["data"]["suggested_document"]["schema_version"] == "1.0"
    finally:
        engine.suggest_final = original


def test_apply_suggestion_uses_api_envelope():
    from tests.test_session_confirmation_api import _StubConversation

    session_store.clear()
    convo = _StubConversation()
    session_store["sess_apply_contract"] = convo

    original = engine.apply_suggestion
    try:
        engine.apply_suggestion = lambda **_kwargs: {
            "session_id": "sess_apply_contract",
            "status": "applied",
            "current_stage": "draft_requirement",
            "document": {"schema_version": "draft"},
            "diff_summary": [],
            "pending_items": [],
            "notes": [],
            "llm_raw_response": None,
            "llm_parse_error": None,
        }

        resp = client.post(
            "/sessions/sess_apply_contract/apply-suggestion",
            json={"suggestion_id": "sug_demo"},
        )

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["status"] == "applied"
        assert payload["data"]["document"]["schema_version"] == "draft"
    finally:
        engine.apply_suggestion = original

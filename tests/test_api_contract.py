from fastapi.testclient import TestClient

import api.server as server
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
    persist_original = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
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
        server._persist_session = persist_original


def test_test_artifacts_query_uses_api_envelope():
    from tests.test_session_confirmation_api import _StubConversation
    from structuring.schema import RequirementDraft
    from structuring.protocol import ExtractionResult

    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                }
            ],
            "atomic_action_plans": [],
        }
    )
    session_store["sess_artifacts"] = convo

    resp = client.get("/sessions/sess_artifacts/test-artifacts")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["code"] == 0
    assert payload["data"]["session_id"] == "sess_artifacts"
    assert payload["data"]["test_cases"][0]["case_id"] == "TC-001"
    assert payload["data"]["test_cases"][0]["plan_present"] is False


def test_generate_test_plans_uses_api_envelope(monkeypatch):
    from tests.test_session_confirmation_api import _StubConversation
    from structuring.schema import RequirementDraft

    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                }
            ],
            "atomic_action_plans": [],
        }
    )
    session_store["sess_plan"] = convo

    original = engine.generate_test_plans
    persist_original = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
        engine.generate_test_plans = lambda **_kwargs: {
            "status": "updated",
            "generated_case_ids": ["TC-001"],
            "skipped_case_ids": [],
            "failed_case_ids": [],
            "atomic_action_plans": [
                {
                    "plan_id": "AP-001",
                    "case_id": "TC-001",
                    "title": "签到成功 execution path",
                    "route_steps": [],
                    "branch_rules": [],
                    "fallback_steps": [],
                    "expected_outcomes": [],
                }
            ],
            "document_summary": {"present": True, "atomic_action_plans": 1},
        }

        resp = client.post("/sessions/sess_plan/test-plans", json={"case_ids": ["TC-001"]})

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["generated_case_ids"] == ["TC-001"]
        assert payload["data"]["atomic_action_plans"][0]["case_id"] == "TC-001"
    finally:
        engine.generate_test_plans = original
        server._persist_session = persist_original


def test_export_test_artifacts_uses_api_envelope(monkeypatch):
    from tests.test_session_confirmation_api import _StubConversation
    from structuring.schema import RequirementDraft

    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                }
            ],
            "atomic_action_plans": [
                {
                    "plan_id": "AP-001",
                    "case_id": "TC-001",
                    "title": "签到成功 execution path",
                    "route_steps": [],
                    "branch_rules": [],
                    "fallback_steps": [],
                    "expected_outcomes": [],
                }
            ],
        }
    )
    session_store["sess_export"] = convo

    original = engine.export_test_artifacts
    try:
        engine.export_test_artifacts = lambda **_kwargs: {
            "session_id": "sess_export",
            "exported_at": "2026-04-22T14:00:00+08:00",
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                }
            ],
            "atomic_action_plans": [
                {
                    "plan_id": "AP-001",
                    "case_id": "TC-001",
                    "title": "签到成功 execution path",
                }
            ],
            "skipped_case_ids": [],
        }

        resp = client.post("/sessions/sess_export/test-artifacts/export", json={"case_ids": ["TC-001"]})

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["test_cases"][0]["case_id"] == "TC-001"
        assert payload["data"]["atomic_action_plans"][0]["case_id"] == "TC-001"
    finally:
        engine.export_test_artifacts = original


def test_create_session_synthesizes_missing_document_and_continues(monkeypatch):
    from structuring.schema import RequirementDraft
    from structuring.protocol import ExtractionResult

    original_process_structured = server.engine.process_structured
    original_persist_session = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
        server.engine.process_structured = lambda _text: (
            RequirementDraft.model_validate({"schema_version": "draft"}),
            "generic",
            ExtractionResult.model_validate(
                server.engine._extractor._normalize_payload(
                    server.engine._build_context("generic", {}, "test input", []),
                    {"status": "need_more_info", "pending_items": [{"path": "time.start", "reason": "Need time"}], "confidence": 0.62, "notes": []},
                    raw_response='{"status":"need_more_info"}',
                    parse_error=None,
                )
            ),
        )

        resp = client.post("/sessions", json={"text": "test input"})

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["status"] == "need_more_info"
        assert payload["data"]["document"]["schema_version"] == "draft"
    finally:
        server._persist_session = original_persist_session
        server.engine.process_structured = original_process_structured

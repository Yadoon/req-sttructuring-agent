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


def test_backfill_request_and_response_models():
    from api.models import BackfillTestCasesData, BackfillTestCasesRequest

    request = BackfillTestCasesRequest.model_validate({"count": 3, "strictness": "balanced", "include_logic": True})
    assert request.count == 3
    assert request.strictness == "balanced"
    assert request.include_logic is True

    response = BackfillTestCasesData.model_validate(
        {
            "session_id": "sess_demo",
            "status": "backfilled",
            "generated_test_cases": 2,
            "merged_test_cases": 5,
            "generated_atomic_action_plans": 2,
            "merged_atomic_action_plans": 4,
            "document_summary": {"present": True, "schema_version": "draft", "test_cases": 5, "atomic_action_plans": 4},
            "document": {"schema_version": "draft", "source_facts": [], "derived_logic": [], "test_cases": [], "atomic_action_plans": []},
        }
    )
    assert response.session_id == "sess_demo"
    assert response.generated_test_cases == 2


def test_backfill_test_cases_uses_api_envelope(monkeypatch):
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
    session_store["sess_backfill"] = convo

    original = engine.backfill_test_cases
    persist_original = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
        engine.backfill_test_cases = lambda **_kwargs: {
            "status": "backfilled",
            "generated_test_cases": 1,
            "merged_test_cases": 2,
            "generated_atomic_action_plans": 1,
            "merged_atomic_action_plans": 1,
            "document_summary": {"present": True, "test_cases": 2, "atomic_action_plans": 1},
            "document": {
                "schema_version": "draft",
                "source_facts": [],
                "derived_logic": [],
                "test_cases": [
                    {"case_id": "TC-001", "title": "签到成功", "test_level": "ui", "priority": "P1", "type": "positive"},
                    {"case_id": "TC-002", "title": "重复点击不可重复领取", "test_level": "ui", "priority": "P1", "type": "negative"},
                ],
                "atomic_action_plans": [
                    {"plan_id": "AP-001", "case_id": "TC-002", "title": "重复点击 execution path", "route_steps": [], "branch_rules": [], "fallback_steps": [], "expected_outcomes": []},
                ],
            },
            "notes": [],
            "confidence": 0.8,
        }

        resp = client.post("/sessions/sess_backfill/test-cases/backfill", json={})

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["code"] == 0
        assert payload["data"]["generated_test_cases"] == 1
        assert payload["data"]["document"]["test_cases"][1]["case_id"] == "TC-002"
    finally:
        engine.backfill_test_cases = original
        server._persist_session = persist_original


def test_backfill_test_cases_does_not_replace_existing_artifacts(monkeypatch):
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
                    "title": "原有用例",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                }
            ],
            "atomic_action_plans": [
                {
                    "plan_id": "AP-001",
                    "case_id": "TC-001",
                    "title": "原有计划",
                    "route_steps": [],
                    "branch_rules": [],
                    "fallback_steps": [],
                    "expected_outcomes": [],
                }
            ],
        }
    )
    session_store["sess_backfill_guard"] = convo

    original = engine.backfill_test_cases
    persist_original = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
        engine.backfill_test_cases = lambda **_kwargs: {
            "status": "backfilled",
            "generated_test_cases": 1,
            "merged_test_cases": 2,
            "generated_atomic_action_plans": 1,
            "merged_atomic_action_plans": 2,
            "document_summary": {"present": True, "test_cases": 2, "atomic_action_plans": 2},
            "document": {
                "schema_version": "draft",
                "source_facts": [],
                "derived_logic": [],
                "test_cases": [
                    {"case_id": "TC-001", "title": "原有用例", "test_level": "ui", "priority": "P1", "type": "positive"},
                    {"case_id": "TC-002", "title": "新增用例", "test_level": "ui", "priority": "P1", "type": "negative"},
                ],
                "atomic_action_plans": [
                    {"plan_id": "AP-001", "case_id": "TC-001", "title": "原有计划", "route_steps": [], "branch_rules": [], "fallback_steps": [], "expected_outcomes": []},
                    {"plan_id": "AP-002", "case_id": "TC-002", "title": "新增计划", "route_steps": [], "branch_rules": [], "fallback_steps": [], "expected_outcomes": []},
                ],
            },
            "notes": [],
            "confidence": 0.8,
        }

        resp = client.post("/sessions/sess_backfill_guard/test-cases/backfill", json={})

        assert resp.status_code == 200
        payload = resp.json()["data"]
        assert payload["document"]["test_cases"][0]["title"] == "原有用例"
        assert payload["document"]["test_cases"][1]["case_id"] == "TC-002"
    finally:
        engine.backfill_test_cases = original
        server._persist_session = persist_original


def test_backfill_test_cases_accepts_escaped_plan_payload(monkeypatch):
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
            "test_cases": [],
            "atomic_action_plans": [],
        }
    )
    session_store["sess_backfill_escape"] = convo

    original = engine.backfill_test_cases
    persist_original = server._persist_session
    try:
        server._persist_session = lambda *_args, **_kwargs: None
        engine.backfill_test_cases = lambda **_kwargs: {
            "status": "backfilled",
            "generated_test_cases": 1,
            "merged_test_cases": 1,
            "generated_atomic_action_plans": 1,
            "merged_atomic_action_plans": 1,
            "document_summary": {"present": True, "test_cases": 1, "atomic_action_plans": 1},
            "document": {
                "schema_version": "draft",
                "source_facts": [],
                "derived_logic": [],
                "test_cases": [
                    {"case_id": "TC-001", "title": "补签成功", "test_level": "ui", "priority": "P1", "type": "positive"}
                ],
                "atomic_action_plans": [
                    {"plan_id": "AP-001", "case_id": "TC-001", "title": "补签成功执行路径", "route_steps": [], "branch_rules": [], "fallback_steps": [], "expected_outcomes": []}
                ],
            },
            "notes": [],
            "confidence": 0.8,
        }

        resp = client.post("/sessions/sess_backfill_escape/test-cases/backfill", json={})

        assert resp.status_code == 200
        payload = resp.json()["data"]
        assert payload["generated_test_cases"] == 1
        assert payload["document"]["atomic_action_plans"][0]["plan_id"] == "AP-001"
    finally:
        engine.backfill_test_cases = original
        server._persist_session = persist_original


def test_backfill_test_case_normalization_maps_old_fields():
    normalized_case = server.engine._normalize_backfill_test_case_item(
        {
            "test_case_id": "tc_001",
            "description": "用户漏签某天，在活动页点击补签并成功扣除元宝",
            "expected_results": ["系统扣除用户 300 元宝", "页面提示补签成功"],
            "related_fact_ids": ["sf_makeup_checkin_cost", "sf_daily_reward_yuanbao"],
            "related_logic_ids": ["dl_makeup_rule", "dl_daily_reward_rule"],
        }
    )
    normalized_plan = server.engine._normalize_backfill_atomic_action_plan_item(
        {
            "test_case_id": "tc_001",
            "title": "补签成功扣除元宝并发放基础奖励 - 原子操作计划",
            "steps": [
                {"step_id": 1, "description": "设置用户初始状态"},
                {"step_id": 2, "description": "导航至签到活动页面"},
                {"step_id": 3, "description": "点击补签按钮"},
            ],
        }
    )

    assert normalized_case["case_id"] == "tc_001"
    assert normalized_case["title"].startswith("用户漏签")
    assert normalized_case["assertions"][0]["expected_value"] == "系统扣除用户 300 元宝"
    assert normalized_plan["case_id"] == "tc_001"
    assert normalized_plan["route_steps"][0]["step_id"] == "1"
    assert normalized_plan["route_steps"][0]["action"] == "设置用户初始状态"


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

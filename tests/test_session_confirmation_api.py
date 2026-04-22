from fastapi.testclient import TestClient

from api.coordinator import format_validation_error_details
from api.server import app, session_store
from api.errors import ConfirmationConflictError
from structuring.schema import RequirementDraft, RequirementDocument
from structuring.schema import materialize_requirement_document, requirement_confirmation_details
from pydantic import ValidationError


client = TestClient(app)


class _StubConversation:
    def __init__(self):
        self.state = type("State", (), {"value": "draft_requirement"})()
        self.round = 1
        self.document = None
        self.extraction = None
        context = type(
            "Context",
            (),
            {
                "skill_name": "绛惧埌",
                "conversation_history": [],
                "similar_cases": [],
                "pending_items": [],
                "pending_items": [],
                "archive_state": "open",
                "stage": "draft_requirement",
            },
        )()

        class _Coordinator:
            def __init__(self, ctx):
                self.context = ctx

            def confirm_requirement(self):
                details = requirement_confirmation_details(self.outer.document)
                if details:
                    raise ConfirmationConflictError(
                        "document is not confirmable yet",
                        details=details,
                    )
                self.context.stage = "confirm_requirement"
                self.context.archive_state = "requirement_confirmed"
                self.context.pending_items = []

            def reopen_requirement(self):
                self.context.stage = "draft_requirement"
                self.context.archive_state = "open"

            def confirm_test(self):
                if self.outer.document is None:
                    raise ConfirmationConflictError(
                        "document is not confirmable yet",
                        details=[{"path": "document", "message": "no document available to confirm"}],
                    )
                try:
                    self.outer.document = materialize_requirement_document(self.outer.document)
                except ValidationError as e:
                    raise ConfirmationConflictError(
                        "document is not confirmable yet",
                        details=format_validation_error_details(
                            e.errors(),
                            lambda path: path,
                        ),
                    ) from e
                self.context.stage = "confirm_test"
                self.context.archive_state = "test_confirmed"
                self.context.pending_items = []

            def reopen_test(self):
                self.context.stage = "draft_test"
                self.context.archive_state = "open"

            def archive(self):
                self.context.stage = "archived"
                self.context.archive_state = "archived"

        coordinator = _Coordinator(context)
        coordinator.outer = self
        self._coordinator = coordinator


def test_session_response_exposes_pending_items():
    session_store.clear()
    session_store["sess_test"] = _StubConversation()

    resp = client.get("/sessions/sess_test")

    assert resp.status_code == 200
    payload = resp.json().get("data", resp.json())
    assert "pending_items" in payload
    assert payload["pending_items"] == []


def test_session_message_flow_keeps_previous_document_state():
    session_store.clear()

    class _TurnAI:
        def __init__(self):
            self.calls = 0

        def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
            self.calls += 1
            call_no = self.calls

            class _Trace:
                parsed = {
                    "status": "need_more_info",
                    "document": {
                        "schema_version": "draft",
                        "activity": {"name": "monthly gift pack"},
                        "time": {"end": "tomorrow"} if call_no == 2 else {},
                    },
                    "pending_items": [] if call_no == 2 else [{"path": "time.end", "reason": "Need time"}],
                    "confidence": 0.8,
                    "notes": [],
                }
                raw_response = "{}"
                parse_error = None

            return _Trace()

    from structuring import StructuringEngine
    from api.conversation_structured import StructuredConversation

    class _Skills:
        def best_match(self, _):
            return {"skill": "gift_pack", "target_schema": "RequirementDraft"}

        def get(self, skill_name):
            return {"skill": skill_name, "target_schema": "RequirementDraft"}

        def get_pending_items(self, skill_name, extracted):
            return []

    class _Retriever:
        def search(self, *args, **kwargs):
            return []

    convo = StructuredConversation(StructuringEngine(_Skills(), _Retriever(), _TurnAI(), {}), 5)
    convo._questioner = None
    convo.handle_input("activity name is monthly gift pack")
    convo.handle_input("end time is tomorrow")
    payload = convo.document.model_dump()

    assert payload["activity"]["name"] == "monthly gift pack"
    assert payload["time"]["end"] == "tomorrow"


def test_pending_item_fields_are_exposed():
    from structuring.protocol import PendingItem, PendingItemStatus, PriorityLevel

    item = PendingItem(
        path="time.start",
        status=PendingItemStatus.blocked,
        reason="Need planner confirmation",
        priority=PriorityLevel.high,
        source="pending_items",
        blocking_by=["time.timezone"],
    )

    data = item.model_dump()

    assert data["path"] == "time.start"
    assert data["status"] == "blocked"
    assert data["source"] == "pending_items"
    assert data["blocking_by"] == ["time.timezone"]


def test_confirmation_endpoints_exist():
    session_store.clear()
    session_store["sess_test"] = _StubConversation()
    session_store["sess_test"].document = RequirementDocument.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
        }
    )
    resp = client.post("/sessions/sess_test/confirm-requirement")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "confirm_requirement"
    resp = client.post("/sessions/sess_test/reopen-requirement")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "draft_requirement"
    resp = client.post("/sessions/sess_test/confirm-test")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "confirm_test"
    resp = client.post("/sessions/sess_test/reopen-test")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "draft_test"
    resp = client.post("/sessions/sess_test/archive")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "archived"


def test_suggestion_endpoints_exist():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "姣忔湀绛惧埌绀煎寘"},
            "source_facts": [{"text": "姣忔湀绛惧埌绀煎寘"}],
            "derived_logic": [{"name": "绛惧埌鍚庡彂鏀惧鍔?"}],
            "test_cases": [{"title": "绛惧埌鎴愬姛", "priority": "P1", "type": "positive"}],
        }
    )
    session_store["sess_suggest"] = convo

    resp = client.post("/sessions/sess_suggest/suggest-final")
    assert resp.status_code == 200
    payload = resp.json().get("data", resp.json())
    assert payload["status"] == "suggested"
    assert payload["suggested_document"]["metadata"]["project_id"] == "demo"
    assert payload["suggested_document"]["source_facts"][0]["fact_id"].startswith("F-")

    apply_resp = client.post(
        "/sessions/sess_suggest/apply-suggestion",
        json={"suggested_document": payload["suggested_document"]},
    )
    assert apply_resp.status_code == 200
    apply_payload = apply_resp.json().get("data", apply_resp.json())
    assert apply_payload["status"] == "applied"
    assert apply_payload["document"]["schema_version"] == "1.0"
    assert apply_payload["document"]["metadata"]["project_id"] == "demo"


def test_session_response_exposes_latest_suggestion_id():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "濮ｅ繑婀€缁涙儳鍩岀粈鐓庡瘶"},
            "source_facts": [{"text": "濮ｅ繑婀€缁涙儳鍩岀粈鐓庡瘶"}],
            "derived_logic": [{"name": "缁涙儳鍩岄崥搴″絺閺€鎯ь殯閸?"}],
            "test_cases": [{"title": "缁涙儳鍩岄幋鎰", "priority": "P1", "type": "positive"}],
        }
    )
    session_store["sess_latest"] = convo

    suggest_resp = client.post("/sessions/sess_latest/suggest-final")
    assert suggest_resp.status_code == 200
    suggestion_id = suggest_resp.json()["data"]["suggestion_id"]

    session_resp = client.get("/sessions/sess_latest")
    assert session_resp.status_code == 200
    payload = session_resp.json()["data"]
    assert payload["latest_suggestion_id"] == suggestion_id
    assert payload["latest_suggestion"]["suggestion_id"] == suggestion_id


def test_apply_suggestion_rejects_missing_parameters():
    session_store.clear()
    session_store["sess_missing_apply"] = _StubConversation()

    resp = client.post("/sessions/sess_missing_apply/apply-suggestion", json={})

    assert resp.status_code == 200
    assert resp.json()["code"] == 1001
    assert resp.json()["message"] == "suggested_document or suggestion_id is required"


def test_apply_suggestion_rejects_unknown_suggestion_id():
    session_store.clear()
    session_store["sess_unknown_apply"] = _StubConversation()

    resp = client.post(
        "/sessions/sess_unknown_apply/apply-suggestion",
        json={"suggestion_id": "sug_missing"},
    )

    assert resp.status_code == 200
    assert resp.json()["code"] == 1001
    assert "not found" in resp.json()["message"]


def test_close_marks_session_closed_without_deleting_file(tmp_path):
    session_store.clear()
    from api import server as server_module

    original_dir = server_module.session_data_dir
    server_module.session_data_dir = tmp_path
    try:
        convo = _StubConversation()
        convo.document = RequirementDraft.model_validate(
            {
                "schema_version": "draft",
                "activity": {"name": "姣忔湀绛惧埌绀煎寘"},
            }
        )
        session_store["sess_close"] = convo

        resp = client.post("/sessions/sess_close/close")
        assert resp.status_code == 200
        assert resp.json()["data"]["status"] == "closed"
        assert (tmp_path / "sess_close.json").exists()
    finally:
        server_module.session_data_dir = original_dir


def test_confirm_requirement_rejects_empty_draft_document():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
        }
    )
    session_store["sess_draft"] = convo

    resp = client.post("/sessions/sess_draft/confirm-requirement")

    assert resp.status_code == 200
    assert resp.json()["code"] == 1007
    assert resp.json()["message"] == "document is not confirmable yet"
    assert resp.json()["data"]["details"]


def test_confirm_requirement_accepts_final_document():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDocument.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
        }
    )
    session_store["sess_final"] = convo

    resp = client.post("/sessions/sess_final/confirm-requirement")

    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "confirm_requirement"


def test_confirm_requirement_accepts_requirement_draft_without_final_test_fields():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "姣忔湀绛惧埌绀煎寘"},
            "time": {"start": "姣忔湀1鏃?00:00:00", "end": "姣忔湀鏈€鍚庝竴澶?23:59:59"},
            "test_cases": [{"title": "repeat check-in", "expected": "single success only", "tags": ["repeat check-in"]}],
        }
    )
    session_store["sess_confirmable_draft"] = convo

    resp = client.post("/sessions/sess_confirmable_draft/confirm-requirement")

    assert resp.status_code == 200
    payload = resp.json().get("data", resp.json())
    assert payload["status"] == "confirm_requirement"
    assert payload["document"]["activity"]["name"] == "姣忔湀绛惧埌绀煎寘"


def test_confirm_test_rejects_unconfirmed_draft_document():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "test_cases": [{"case_id": "TC-001"}],
        }
    )
    session_store["sess_test_draft"] = convo

    resp = client.post("/sessions/sess_test_draft/confirm-test")

    assert resp.status_code == 200
    assert resp.json()["code"] == 1007
    assert resp.json()["message"] == "document is not confirmable yet"
    assert resp.json()["data"]["details"]
    assert resp.json()["data"]["details"][0]["path"] == "metadata"


def test_confirm_test_accepts_final_document():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDocument.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
        }
    )
    session_store["sess_test_final"] = convo

    resp = client.post("/sessions/sess_test_final/confirm-test")

    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "confirm_test"


def test_confirm_test_materializes_confirmable_draft():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "绛惧埌鎴愬姛",
                    "test_level": "ui",
                    "priority": "P0",
                    "type": "positive",
                    "linked_logic_ids": [],
                    "preconditions": [],
                    "test_data": [],
                    "steps": [],
                    "assertions": [],
                    "postconditions": [],
                    "tags": [],
                    "confidence": 0.9,
                }
            ],
        }
    )
    session_store["sess_test_confirmable_draft"] = convo

    resp = client.post("/sessions/sess_test_confirmable_draft/confirm-test")

    assert resp.status_code == 200
    payload = resp.json().get("data", resp.json())
    assert payload["status"] == "confirm_test"
    assert payload["document"]["test_cases"][0]["case_id"] == "TC-001"


def test_confirmation_error_paths_use_pending_item_style():
    session_store.clear()
    convo = _StubConversation()
    convo.document = RequirementDraft.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "绛惧埌鎴愬姛",
                }
            ],
        }
    )
    session_store["sess_error_path"] = convo

    resp = client.post("/sessions/sess_error_path/confirm-test")

    assert resp.status_code == 200
    detail_paths = [item["path"] for item in resp.json()["data"]["details"]]
    assert "test_cases[0].test_level" in detail_paths
    assert "test_cases[0].confidence" in detail_paths








from pathlib import Path

from api.coordinator import SharedContext
from api.session_persistence import load_session_payload, payload_to_context, save_session_payload, session_to_payload
from api.conversation_structured import StructuredConversation


class _DummyEngine:
    def __init__(self):
        self._skills = None


def test_session_persistence_round_trip(tmp_path):
    convo = StructuredConversation(_DummyEngine(), 5)
    convo._coordinator.context = SharedContext(
        session_id="sess_001",
        skill_name="gift_pack",
        stage="need_more_info",
        archive_state="open",
        round=2,
        last_user_input="补充时间",
        conversation_history=[{"role": "user", "content": "补充时间"}],
        similar_cases=[{"id": "case_1"}],
        suggestion_cache={"sug_001": {"status": "suggested"}},
    )

    path = tmp_path / "sess_001.json"
    payload = session_to_payload("sess_001", convo)
    save_session_payload(path, payload)
    loaded = load_session_payload(path)
    context = payload_to_context(loaded)

    assert loaded["session_id"] == "sess_001"
    assert loaded["persist_version"] == 1
    assert context.session_id == "sess_001"
    assert context.stage == "need_more_info"
    assert context.archive_state == "open"
    assert context.round == 2
    assert context.suggestion_cache["sug_001"]["status"] == "suggested"


def test_payload_to_context_migrates_legacy_test_case_shapes():
    context = payload_to_context(
        {
            "persist_version": 1,
            "session_id": "sess_legacy",
            "session_state": "need_more_info",
            "session_round": 3,
            "context": {
                "session_id": "sess_legacy",
                "stage": "need_more_info",
                "archive_state": "open",
                "round": 3,
                "document": {
                    "schema_version": "draft",
                    "test_cases": [
                        {
                            "case_id": "TC-001",
                            "title": "legacy case",
                            "test_level": "auto",
                            "priority": "P1",
                            "type": "positive",
                            "preconditions": [{"value": "user is active"}],
                            "steps": [{"action": "tap sign in"}],
                        }
                    ],
                },
            },
        }
    )

    assert context.document is not None
    assert context.document.test_cases[0].preconditions[0].kind.value == "account_state"
    assert context.document.test_cases[0].preconditions[0].scope.value == "test_case"
    assert context.document.test_cases[0].preconditions[0].value == "user is active"
    assert context.document.test_cases[0].steps[0].kind == "click"
    assert context.document.test_cases[0].steps[0].action == "tap sign in"

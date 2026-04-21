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

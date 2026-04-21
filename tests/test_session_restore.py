from api.coordinator import SharedContext
from api.conversation_structured import StructuredConversation
from api.session_persistence import load_all_sessions, session_to_payload, save_session_payload


class _DummyEngine:
    def __init__(self):
        self._skills = None


def test_restore_sessions_loads_persisted_sessions(tmp_path):
    convo = StructuredConversation(_DummyEngine(), 5)
    convo._coordinator.context = SharedContext(
        session_id="sess_001",
        skill_name="gift_pack",
        stage="need_more_info",
        archive_state="open",
        round=2,
        conversation_history=[{"role": "user", "content": "补充时间"}],
    )

    save_session_payload(tmp_path / "sess_001.json", session_to_payload("sess_001", convo))
    restored = load_all_sessions(tmp_path, _DummyEngine(), max_rounds=5)

    assert "sess_001" in restored
    assert restored["sess_001"]._coordinator.context.session_id == "sess_001"
    assert restored["sess_001"]._coordinator.context.stage == "need_more_info"
    assert restored["sess_001"]._coordinator.context.round == 2

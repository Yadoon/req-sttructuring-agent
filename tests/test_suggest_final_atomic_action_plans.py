from types import SimpleNamespace

from structuring import StructuringEngine
from structuring.schema import RequirementDraft


def test_suggest_final_preserves_atomic_action_plans(monkeypatch):
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
            "derived_logic": [{"name": "grant reward after check-in"}],
            "test_cases": [{"title": "check-in success", "priority": "P1", "type": "positive"}],
            "atomic_action_plans": [{"title": "flow after check-in", "case_id": "TC-001"}],
        }
    )
    draft_payload = draft.model_dump()

    engine = StructuringEngine(None, None, None)
    session = SimpleNamespace(
        document=draft,
        _coordinator=SimpleNamespace(
            context=SimpleNamespace(
                session_id="sess_demo",
                stage="draft_requirement",
                skill_name="gift_pack",
                document=draft,
                suggestion_cache={},
            )
        ),
    )

    monkeypatch.setattr(
        engine,
        "_extract_json_trace",
        lambda _messages: SimpleNamespace(
            parsed={
                "status": "candidate",
                "suggested_document": draft_payload,
                "diff_summary": [],
                "remaining_gaps": [],
                "confidence": 0.88,
                "notes": [],
                "assumptions": [],
            },
            raw_response="{}",
            parse_error=None,
        ),
    )

    result = engine.suggest_final(session=session)

    assert result["status"] == "suggested"
    assert result["current_document"]["activity"]["name"] == "monthly gift pack"
    assert result["suggested_document"]["activity"]["name"] == "monthly gift pack"
    assert result["suggested_document"]["atomic_action_plans"][0]["plan_id"].startswith("AP-")

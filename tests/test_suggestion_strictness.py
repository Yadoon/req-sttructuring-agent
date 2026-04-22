from types import SimpleNamespace

from structuring import StructuringEngine
from structuring.schema import RequirementDraft


def test_suggest_final_returns_complete_document(monkeypatch):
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
                "suggested_document": {
                    "schema_version": "draft",
                    "activity": {"name": "monthly gift pack"},
                    "source_facts": [{"text": "monthly gift pack"}],
                },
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

    suggested = result["suggested_document"]
    assert result["status"] == "suggested"
    assert suggested["activity"]["name"] == "monthly gift pack"
    assert suggested["metadata"]["project_id"] == "demo"
    assert "checkin" in suggested
    assert "time" in suggested
    assert "eligibility" in suggested
    assert "participation" in suggested
    assert "exception_rules" in suggested
    assert "data_requirements" in suggested
    assert "source_facts" in suggested
    assert "derived_logic" in suggested
    assert "test_cases" in suggested
    assert "atomic_action_plans" in suggested

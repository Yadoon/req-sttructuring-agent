from types import SimpleNamespace

from structuring import StructuringEngine
from structuring.schema import AtomicActionPlanDraft, RequirementDraft


def test_suggest_final_returns_normalized_diff_shape(monkeypatch):
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
            "derived_logic": [{"name": "grant reward after check-in"}],
            "test_cases": [{"title": "check-in success", "priority": "P1", "type": "positive"}],
        }
    )
    draft_payload = draft.model_dump()
    atomic_plan_payload = AtomicActionPlanDraft.model_validate(
        {
            "title": "check-in flow",
            "case_id": "TC-001",
            "route_steps": [],
            "branch_rules": [],
            "fallback_steps": [],
            "expected_outcomes": [],
        }
    ).model_dump()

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
                    **draft_payload,
                    "test_cases": [
                        {
                            **draft_payload["test_cases"][0],
                            "title": "check-in success improved",
                        }
                    ],
                        "atomic_action_plans": [
                            {
                                **atomic_plan_payload,
                            }
                        ],
                    }
            },
            raw_response="{}",
            parse_error=None,
        ),
    )

    result = engine.suggest_final(session=session)

    assert result["diff_summary"]
    diff_item = result["diff_summary"][0]
    assert set(diff_item) >= {"path", "change_type", "current", "suggested", "label"}
    assert "before" not in diff_item
    assert "after" not in diff_item
    assert "source" not in diff_item

from types import SimpleNamespace

from structuring import StructuringEngine
from structuring.schema import RequirementDraft


def test_suggest_final_computes_wrapper_metadata_in_backend(monkeypatch):
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
        }
    )
    draft_payload = {
        "schema_version": "draft",
        "activity": {"name": "monthly gift pack"},
        "source_facts": [{"text": "monthly gift pack"}],
    }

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
                "suggested_document": draft_payload,
            },
            raw_response="{}",
            parse_error=None,
        ),
    )

    result = engine.suggest_final(session=session)

    assert result["status"] == "suggested"
    suggested = result["suggested_document"]
    assert suggested["activity"]["name"] == "monthly gift pack"
    assert "metadata" in suggested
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
    assert result["diff_summary"]
    assert result["remaining_gaps"]


def test_suggest_final_requires_suggested_document(monkeypatch):
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
            "derived_logic": [{"name": "grant reward after check-in"}],
            "test_cases": [{"title": "check-in success", "priority": "P1", "type": "positive"}],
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
        lambda _messages: SimpleNamespace(parsed={}, raw_response="{}", parse_error=None),
    )

    try:
        engine.suggest_final(session=session)
        assert False, "suggest_final should require suggested_document"
    except ValueError as exc:
        assert "suggested_document" in str(exc)


def test_suggest_final_fails_when_tool_args_are_empty(monkeypatch):
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
        }
    )
    draft_payload = {
        "schema_version": "draft",
        "activity": {"name": "monthly gift pack"},
        "source_facts": [{"text": "monthly gift pack"}],
    }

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

    calls = {"count": 0}

    def _trace(_messages):
        calls["count"] += 1
        return SimpleNamespace(parsed={}, raw_response="{}", parse_error=None)

    monkeypatch.setattr(engine, "_extract_json_trace", _trace)

    try:
        engine.suggest_final(session=session)
        assert False, "suggest_final should fail immediately on empty tool args"
    except ValueError as exc:
        assert "suggested_document" in str(exc)
    assert calls["count"] == 1

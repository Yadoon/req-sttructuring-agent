from structuring.prompt import build_suggestion_prompt, build_suggestion_tool_spec


def test_build_suggestion_prompt_requires_full_schema_shape():
    messages = build_suggestion_prompt(
        {"schema_version": "draft", "activity": {"name": "monthly gift pack"}},
        session_id="sess_demo",
        current_stage="draft_requirement",
        skill_name="gift_pack",
    )
    suggestion_spec = build_suggestion_tool_spec()

    system_prompt = messages[0]["content"]
    user_prompt = messages[1]["content"]

    assert "Generate a complete candidate requirement document" in suggestion_spec["description"]
    assert "do not return empty tool args" in system_prompt.lower()
    assert "Complete the draft document into a final candidate" in user_prompt
    assert "Return only a non-empty suggested_document JSON object" in user_prompt
    assert '"current_document": {' in user_prompt

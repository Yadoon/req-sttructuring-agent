from structuring.agents import ExtractorAgent
from structuring.llm_client import LLMJSONTrace
from structuring.protocol import PromptContext


class DummyAI:
    def __init__(self):
        self.calls = []

    def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
        self.calls.append(
            {
                "messages": messages,
                "tool_name": tool_name,
                "tool_description": tool_description,
                "tool_parameters": tool_parameters,
                "temperature": temperature,
            }
        )
        return LLMJSONTrace(
            parsed={
                "status": "complete",
                "document": {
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
                    "coverage": None,
                    "audit": None,
                },
                "pending_items": [],
                "confidence": 0.9,
                "notes": [],
            },
            raw_response='{"status":"complete"}',
            parse_error=None,
        )


def test_extractor_agent_uses_tool_schema():
    ai = DummyAI()
    agent = ExtractorAgent(ai)
    context = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {
                "skill": "gift_pack",
                "fields": [],
                "question_order": [],
                "required_groups": [],
                "field_strategy": {},
            },
            "current_document": None,
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "五一礼包"}],
            "similar_cases": [],
        }
    )

    result, raw_fields = agent.extract(context)

    assert result.status.value == "complete"
    assert raw_fields["document"]["metadata"]["project_id"] == "demo"
    assert ai.calls[0]["tool_name"] == "extract_requirement"
    assert "document" in ai.calls[0]["tool_parameters"]["required"]
    assert "pending_items" in ai.calls[0]["tool_parameters"]["required"]
    assert ai.calls[0]["tool_parameters"]["$defs"]["WorkflowStatus"]["enum"] == [
        "need_more_info",
        "complete",
        "invalid",
    ]
    assert ai.calls[0]["tool_parameters"]["$defs"]["RequirementDraft"]["type"] == "object"
    assert ai.calls[0]["tool_parameters"]["$defs"]["RequirementDraft"]["required"] == [
        "schema_version",
        "metadata",
        "activity",
        "checkin",
        "time",
        "eligibility",
        "participation",
        "source_facts",
        "pending_items",
    ]
    assert ai.calls[0]["tool_parameters"]["$defs"]["DraftMetadata"]["required"] == ["project_id"]
    assert ai.calls[0]["tool_parameters"]["$defs"]["ActivityInfoDraft"]["required"] == ["name"]
    assert ai.calls[0]["tool_parameters"]["$defs"]["CheckinInfoDraft"]["required"] == ["method"]
    assert ai.calls[0]["tool_parameters"]["$defs"]["TimeInfoDraft"]["required"] == ["start", "end"]
    assert ai.calls[0]["tool_parameters"]["$defs"]["SourceFactDraft"]["required"] == ["text"]


def test_extractor_agent_uses_patch_schema_for_follow_up():
    ai = DummyAI()
    agent = ExtractorAgent(ai)
    context = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {
                "skill": "gift_pack",
                "fields": [],
                "question_order": [],
                "required_groups": [],
                "field_strategy": {},
            },
            "current_document": {
                "schema_version": "draft",
                "activity": {"name": "monthly gift pack"},
            },
            "pending_items": [{"path": "time.end", "reason": "Need clarification"}],
            "conversation_history": [{"role": "user", "content": "end time is tomorrow"}],
            "similar_cases": [],
        }
    )

    agent.extract(context)

    assert ai.calls[0]["tool_name"] == "patch_requirement"
    assert "RequirementDraftPatch" in ai.calls[0]["tool_parameters"]["$defs"]


def test_extractor_agent_requires_tool_use():
    class LegacyAI:
        def extract_json(self, messages, temperature=0.1):
            return {}

    agent = ExtractorAgent(LegacyAI())
    context = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {
                "skill": "gift_pack",
                "fields": [],
                "question_order": [],
                "required_groups": [],
                "field_strategy": {},
            },
            "current_document": None,
                "pending_items": [],
            "conversation_history": [{"role": "user", "content": "五一礼包"}],
            "similar_cases": [],
        }
    )

    try:
        agent.extract(context)
        assert False, "ExtractorAgent should require chat_with_tool"
    except RuntimeError as exc:
        assert "chat_with_tool" in str(exc)


def test_extractor_agent_marks_minimal_tool_payload_invalid():
    class MinimalAI:
        def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
            return LLMJSONTrace(
                parsed={"status": "need_more_info", "confidence": 0.62},
                raw_response='{"status":"need_more_info","confidence":0.62}',
                parse_error=None,
            )

    agent = ExtractorAgent(MinimalAI())
    context = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {
                "skill": "gift_pack",
                "fields": [],
                "question_order": [],
                "required_groups": [],
                "field_strategy": {},
            },
            "current_document": None,
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "浜斾竴绀煎寘"}],
            "similar_cases": [],
        }
    )

    try:
        agent.extract(context)
        assert False, "ExtractorAgent should reject payloads without document"
    except ValueError as exc:
        assert "missing required fields document" in str(exc)

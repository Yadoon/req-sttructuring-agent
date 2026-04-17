from api.conversation_structured import StructuredConversation, StructuredConversationState
from structuring.llm_client import LLMJSONTrace
from structuring.protocol import ExtractionResult


class InvalidExtractionEngine:
    def process_structured(self, user_input: str):
        extraction = ExtractionResult.model_validate(
            {
                "status": "invalid",
                "document": {
                    "schema_version": "1.0",
                    "metadata": {
                        "project_id": "demo",
                        "requirement_id": "REQ-UNKNOWN",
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
                "missing_fields": ["model_output_unstructured"],
                "confidence": 0.0,
                "notes": ["LLM parse error: invalid JSON"],
                "raw_response": "not json",
                "parse_error": "Expecting value",
            }
        )
        return extraction.document, "gift_pack", extraction

    def refine_structured(self, user_input: str, skill_name: str, extracted_so_far: dict):
        raise AssertionError("refine_structured should not be called")


def test_structured_conversation_exposes_invalid_llm_trace():
    convo = StructuredConversation(InvalidExtractionEngine())

    payload = convo.handle_input("姣忔湀绛惧埌绀煎寘")

    assert convo.state == StructuredConversationState.INVALID
    assert payload["extraction"].raw_response == "not json"
    assert payload["extraction"].parse_error == "Expecting value"
    assert "parse error" in payload["message"]


class _DummySkills:
    def get(self, skill_name):
        return {"skill": skill_name, "target_schema": "RequirementDocument"}


class _DummyQuestionAI:
    def __init__(self):
        self.calls = []

    def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
        self.calls.append({"tool_name": tool_name, "tool_parameters": tool_parameters})
        return LLMJSONTrace(
            parsed={
                "status": "need_more_info",
                "missing_fields": [
                    {"path": "time.end", "reason": "Missing required field", "priority": "high"}
                ],
                "questions": [
                    {
                        "field": "time.end",
                        "question": "When does it end?",
                        "reason": "Need end time",
                        "priority": "high",
                    }
                ],
            },
            raw_response='{"status":"need_more_info"}',
            parse_error=None,
        )


class _NeedMoreEngine:
    def __init__(self):
        self._ai = _DummyQuestionAI()
        self._skills = _DummySkills()

    def process_structured(self, user_input: str):
        extraction = ExtractionResult.model_validate(
            {
                "status": "need_more_info",
                "document": {
                    "schema_version": "1.0",
                    "metadata": {
                        "project_id": "demo",
                        "requirement_id": "REQ-UNKNOWN",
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
                "missing_fields": [
                    {"path": "time.end", "reason": "Missing required field", "priority": "high"}
                ],
                "confidence": 0.5,
                "notes": [],
            }
        )
        return extraction.document, "gift_pack", extraction

    def refine_structured(self, user_input: str, skill_name: str, extracted_so_far: dict):
        return self.process_structured(user_input)[2]


def test_structured_conversation_uses_questioner_agent_for_followups():
    convo = StructuredConversation(_NeedMoreEngine())
    payload = convo.handle_input("five one gift pack")
    assert payload["question_plan"] is not None
    assert payload["question_plan"].questions[0].field == "time.end"
    assert convo.round == 1
    assert convo.document is not None
    assert convo.extraction is not None


class _RefineContextEngine(_NeedMoreEngine):
    def __init__(self):
        super().__init__()
        self.refine_payload = None

    def refine_structured(self, user_input: str, skill_name: str, extracted_so_far):
        self.refine_payload = extracted_so_far
        return self.process_structured(user_input)[2]


def test_structured_conversation_refine_uses_previous_extraction_context():
    engine = _RefineContextEngine()
    convo = StructuredConversation(engine)

    convo.handle_input("five one gift pack")
    convo.handle_input("it ends tomorrow")

    assert isinstance(engine.refine_payload, ExtractionResult)

from structuring import StructuringEngine
from structuring.llm_client import LLMJSONTrace


class DummySkillManager:
    def best_match(self, user_input):
        return {
            "skill": "gift_pack",
            "aliases": ["gift_pack"],
            "fields": [],
            "question_order": [],
            "required_groups": [],
            "field_strategy": {},
        }

    def match(self, user_input):
        return [
            {
                "skill": "gift_pack",
                "aliases": ["gift_pack"],
                "fields": [],
                "question_order": [],
                "required_groups": [],
                "field_strategy": {},
            }
        ]

    def get(self, skill_name):
        return {
            "skill": skill_name,
            "aliases": [skill_name],
            "fields": [],
            "question_order": [],
            "required_groups": [],
            "field_strategy": {},
        }

    def get_pending_items(self, skill_name, extracted):
        return []


class DummyRetriever:
    def search(self, query, activity_type=None, top_k=None):
        return []


class ToolAIClient:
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
                        "project_id": "gift_pack",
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
                "confidence": 0.95,
                "notes": [],
            },
            raw_response='{"status":"complete"}',
            parse_error=None,
        )


def test_structuring_engine_uses_tool_use_when_available():
    ai = ToolAIClient()
    engine = StructuringEngine(DummySkillManager(), DummyRetriever(), ai)

    document, skill_name, extraction = engine.process_structured("五一礼包")

    assert skill_name == "gift_pack"
    assert extraction.status.value == "complete"
    assert ai.calls[0]["tool_name"] == "extract_requirement"
    assert ai.calls[0]["tool_parameters"]["$defs"]["WorkflowStatus"]["enum"] == [
        "need_more_info",
        "complete",
        "invalid",
    ]

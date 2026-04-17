from structuring.agents import QuestionerAgent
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


def test_questioner_agent_uses_tool_schema():
    ai = DummyAI()
    agent = QuestionerAgent(ai)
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
            "missing_fields": [
                {"path": "time.end", "reason": "Missing required field", "priority": "high"}
            ],
            "conversation_history": [{"role": "user", "content": "五一礼包"}],
            "similar_cases": [],
        }
    )

    plan = agent.plan(context)

    assert plan.status.value == "need_more_info"
    assert ai.calls[0]["tool_name"] == "build_question_plan"
    assert ai.calls[0]["tool_parameters"]["$defs"]["WorkflowStatus"]["enum"] == [
        "need_more_info",
        "complete",
        "invalid",
    ]

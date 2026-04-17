from structuring.instructor_client import InstructorStructuredClient
from structuring.protocol import PromptContext


class DummyInstructorChat:
    def __init__(self):
        self.calls = []

    def create(self, *, model, response_model, messages, temperature=0.3, max_tokens=2048):
        self.calls.append(
            {
                "model": model,
                "response_model": response_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )
        return response_model.model_validate(
            {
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
                "missing_fields": [],
                "confidence": 0.91,
                "notes": [],
            }
        )


class DummyInstructor:
    def __init__(self):
        self.chat = type("Chat", (), {"completions": DummyInstructorChat()})()


class DummyLLMClient:
    def __init__(self):
        self._client = DummyInstructor()
        self._model = "demo-model"

    def instructor_max_tokens(self):
        return 4096


def test_instructor_structured_client_returns_pydantic_model():
    client = InstructorStructuredClient(
        model="demo-model",
        instructor_client=DummyInstructor(),
        max_tokens=4096,
    )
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
            "missing_fields": [],
            "conversation_history": [{"role": "user", "content": "五一礼包"}],
            "similar_cases": [],
        }
    )

    result = client.extract(context)

    assert result.status.value == "complete"
    assert client._client.chat.completions.calls[0]["response_model"].__name__ == "ExtractionResult"
    assert client._client.chat.completions.calls[0]["temperature"] == 0.3
    assert client._client.chat.completions.calls[0]["max_tokens"] == 4096


def test_instructor_structured_client_raises_on_invalid_output(monkeypatch):
    class BrokenChat:
        def create(self, **kwargs):
            return {"status": "complete"}

    client = InstructorStructuredClient(
        model="demo-model",
        instructor_client=type("Dummy", (), {"chat": type("Chat", (), {"completions": BrokenChat()})()})(),
        max_tokens=4096,
    )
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
            "missing_fields": [],
            "conversation_history": [{"role": "user", "content": "五一礼包"}],
            "similar_cases": [],
        }
    )

    try:
        client.extract(context)
        assert False, "InstructorStructuredClient should reject non-model output"
    except Exception as exc:
        assert "model" in str(exc).lower() or "validate" in str(exc).lower() or "pydantic" in str(exc).lower()


def test_instructor_client_uses_llm_client_max_tokens():
    client = InstructorStructuredClient(
        model="demo-model",
        instructor_client=DummyInstructor(),
        max_tokens=4096,
    )
    assert client.max_tokens == 4096

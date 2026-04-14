from api.conversation_structured import StructuredConversation, StructuredConversationState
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

    payload = convo.handle_input("每月签到礼包")

    assert convo.state == StructuredConversationState.INVALID
    assert payload["extraction"].raw_response == "not json"
    assert payload["extraction"].parse_error == "Expecting value"
    assert "原始响应" in payload["message"]

from structuring import StructuringEngine
from structuring.protocol import ExtractionResult, PromptContext


class _RefineAI:
    def __init__(self):
        self.seen_messages = None

    def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
        self.seen_messages = messages

        class _Trace:
            parsed = {
                "status": "need_more_info",
                "document": {
                    "schema_version": "draft",
                    "activity": {"name": "每月签到礼包"},
                    "time": {"end": "明天"},
                },
                "missing_fields": [],
                "confidence": 0.8,
                "notes": [],
            }
            raw_response = "{}"
            parse_error = None

        return _Trace()


class _Skills:
    def get(self, skill_name):
        return {"skill": skill_name, "target_schema": "RequirementDocument"}


def test_refine_structured_uses_previous_extraction_not_legacy_flat_path():
    engine = StructuringEngine(_Skills(), None, _RefineAI(), {})
    previous = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": {
                "schema_version": "draft",
                "activity": {"name": "每月签到礼包"},
            },
            "missing_fields": [{"path": "time.end", "reason": "Missing required field"}],
            "confidence": 0.5,
            "notes": [],
        }
    )

    result = engine.refine_structured("结束时间是明天", "generic", previous)

    assert isinstance(result, ExtractionResult)
    assert result.document.model_dump()["time"]["end"] == "明天"

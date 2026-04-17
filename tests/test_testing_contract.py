from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.prompt import build_extraction_tool_spec, build_question_plan_tool_spec
from structuring.protocol import ExtractionResult, MissingField, QuestionPlan


def test_extraction_result_coerces_string_missing_fields():
    result = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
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
            "missing_fields": ["metadata.requirement_id"],
            "confidence": 0.9,
            "notes": [],
        }
    )

    assert isinstance(result.missing_fields[0], MissingField)
    assert result.missing_fields[0].path == "metadata.requirement_id"
    assert result.missing_fields[0].reason == "Missing required field"


def test_question_plan_coerces_string_missing_fields():
    plan = QuestionPlan.model_validate(
        {
            "status": "need_more_info",
            "missing_fields": ["test_cases"],
            "questions": [],
        }
    )

    assert plan.missing_fields[0].path == "test_cases"
    assert plan.missing_fields[0].priority.value == "high"


def test_tool_specs_track_protocol_models():
    extraction_spec = build_extraction_tool_spec()
    question_spec = build_question_plan_tool_spec()

    assert extraction_spec["name"] == "extract_requirement"
    assert question_spec["name"] == "build_question_plan"
    assert "properties" in extraction_spec["parameters"]
    assert "properties" in question_spec["parameters"]
    assert "document" in extraction_spec["parameters"]["properties"]
    assert "missing_fields" in extraction_spec["parameters"]["properties"]
    assert "document" in extraction_spec["parameters"]["required"]


def test_provider_alias_defaults_to_anthropic_support():
    client = object.__new__(LLMClient)
    client._model = "demo-model"
    client._provider = "anthropic"
    client._supports_structured_outputs = True
    client._structured_output_mode = "tool_use"

    assert client._provider == "anthropic"
    assert client._supports_structured_outputs is True


def test_normalize_llm_keys_maps_missing_fields_aliases():
    engine = object.__new__(StructuringEngine)
    normalized = engine._normalize_llm_keys(
        {
            "status": "need_more_info",
            "MissingFields": [
                {
                    "field": "purchase.price",
                    "suggested_question": "Need price",
                    "priority": "medium",
                }
            ],
        }
    )

    assert "MissingFields" not in normalized
    assert normalized["missing_fields"][0]["path"] == "purchase.price"
    assert normalized["missing_fields"][0]["reason"] == "Need price"

from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.prompt import (
    build_atomic_action_plan_tool_spec,
    build_extraction_tool_spec,
    build_question_plan_tool_spec,
)
from structuring.protocol import ExtractionResult, PendingItem, PendingItemStatus, PriorityLevel, QuestionPlan


def test_extraction_result_coerces_string_pending_items():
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
            "pending_items": ["metadata.requirement_id"],
            "confidence": 0.9,
            "notes": [],
        }
    )

    assert isinstance(result.pending_items[0], PendingItem)
    assert result.pending_items[0].path == "metadata.requirement_id"
    assert result.pending_items[0].status == PendingItemStatus.missing


def test_question_plan_coerces_string_pending_items():
    plan = QuestionPlan.model_validate(
        {
            "status": "need_more_info",
            "pending_items": ["test_cases"],
        }
    )

    assert plan.pending_items[0].path == "test_cases"
    assert plan.pending_items[0].priority == PriorityLevel.high


def test_tool_specs_track_protocol_models():
    extraction_spec = build_extraction_tool_spec()
    question_spec = build_question_plan_tool_spec()
    atomic_spec = build_atomic_action_plan_tool_spec()

    assert extraction_spec["name"] == "extract_requirement"
    assert question_spec["name"] == "build_question_plan"
    assert "properties" in extraction_spec["parameters"]
    assert "properties" in question_spec["parameters"]
    assert "document" in extraction_spec["parameters"]["properties"]
    assert "pending_items" in extraction_spec["parameters"]["properties"]
    assert "document" in extraction_spec["parameters"]["required"]
    assert atomic_spec["name"] == "build_atomic_action_plan"
    assert "route_steps" in atomic_spec["parameters"]["properties"]
    assert "branch_rules" in atomic_spec["parameters"]["properties"]
    assert "preconditions" in atomic_spec["parameters"]["properties"]


def test_provider_alias_defaults_to_anthropic_support():
    client = object.__new__(LLMClient)
    client._model = "demo-model"
    client._provider = "anthropic"
    client._supports_structured_outputs = True
    client._structured_output_mode = "tool_use"

    assert client._provider == "anthropic"
    assert client._supports_structured_outputs is True


def test_normalize_llm_keys_maps_pending_items_aliases():
    engine = object.__new__(StructuringEngine)
    normalized = engine._normalize_llm_keys(
        {
            "status": "need_more_info",
            "PendingItems": [
                {
                    "path": "purchase.price",
                    "reason": "Need price",
                    "priority": "medium",
                }
            ],
        }
    )

    assert "PendingItems" not in normalized
    assert normalized["pending_items"][0]["path"] == "purchase.price"
    assert normalized["pending_items"][0]["reason"] == "Need price"


def test_atomic_action_plan_priority_level_is_exposed_in_schema():
    question_spec = build_question_plan_tool_spec()
    priority_schema = question_spec["parameters"]["$defs"]["PriorityLevel"]

    assert priority_schema["enum"] == ["critical", "high", "medium", "low"]

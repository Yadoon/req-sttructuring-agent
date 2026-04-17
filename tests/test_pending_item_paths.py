from api.coordinator import ConversationCoordinator
from structuring.protocol import ExtractionResult, QuestionPlan


def _document_payload():
    return {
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
    }


def test_pending_items_paths_are_canonicalized_from_extraction():
    coordinator = ConversationCoordinator()
    extraction = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": _document_payload(),
            "missing_fields": [
                {"path": "SourceFacts[0].id", "reason": "missing fact id"},
                {"path": "DerivedLogic[0].description", "reason": "missing logic name"},
                {"path": "TestCases[0].scenario", "reason": "missing case title"},
            ],
            "confidence": 0.9,
            "notes": [],
        }
    )

    coordinator.update_extraction("generic", extraction.document, extraction)

    assert [item.path for item in coordinator.context.pending_items] == [
        "source_facts[0].fact_id",
        "derived_logic[0].name",
        "test_cases[0].title",
    ]


def test_pending_items_paths_are_canonicalized_from_question_plan():
    coordinator = ConversationCoordinator()
    plan = QuestionPlan.model_validate(
        {
            "status": "need_more_info",
            "missing_fields": [
                {"path": "TestCases[0].group", "reason": "missing case group"},
            ],
            "questions": [],
        }
    )

    coordinator.update_question_plan(plan)

    assert coordinator.context.pending_items[0].path == "test_cases[0].tags"

from structuring import StructuringEngine
from structuring.protocol import ExtractionResult, PromptContext
from structuring.schema import RequirementDraft, merge_requirement_draft


def test_draft_document_section_keys_are_mapped_to_canonical_names():
    engine = object.__new__(StructuringEngine)
    context = PromptContext.model_validate(
        {
            "skill_name": "generic",
            "skill_spec": {},
            "current_document": None,
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "签到活动"}],
            "similar_cases": [],
        }
    )

    normalized = engine._normalize_extraction_payload(
        context,
        {
            "status": "need_more_info",
            "document": {
                "SourceFacts": [
                    {"id": "SF-01", "content": "活动名称：每月签到礼包", "confidence": 0.8}
                ],
                "DerivedLogic": [
                    {"id": "DL-01", "description": "同一自然日内不可重复领取", "confidence": 0.7}
                ],
                "TestCases": [
                    {
                        "id": "TC-01",
                        "scenario": "同一天重复点击签到",
                        "group": "限制规则",
                        "expected": "不可重复领取",
                        "confidence": 0.75,
                    }
                ],
            },
            "pending_items": [],
            "confidence": 0.62,
            "notes": [],
        },
    )

    result = ExtractionResult.model_validate(normalized)
    document = result.document.model_dump()

    assert document["source_facts"][0]["fact_id"] == "SF-01"
    assert document["source_facts"][0]["text"] == "活动名称：每月签到礼包"
    assert document["derived_logic"][0]["logic_id"] == "DL-01"
    assert document["derived_logic"][0]["name"] == "同一自然日内不可重复领取"
    assert document["test_cases"][0]["case_id"] == "TC-01"
    assert document["test_cases"][0]["title"] == "同一天重复点击签到"
    assert document["test_cases"][0]["tags"] == ["限制规则"]


def test_draft_test_case_compatibility_defaults_old_step_shapes():
    engine = object.__new__(StructuringEngine)
    context = PromptContext.model_validate(
        {
            "skill_name": "generic",
            "skill_spec": {},
            "current_document": None,
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "签到活动"}],
            "similar_cases": [],
        }
    )

    normalized = engine._normalize_extraction_payload(
        context,
        {
            "status": "need_more_info",
            "document": {
                "test_cases": [
                    {
                        "title": "legacy case",
                        "preconditions": [
                            {
                                "kind": "state",
                                "value": "用户当日未签到",
                            }
                        ],
                        "steps": [
                            {
                                "action": "用户执行签到",
                                "target": "sign_in_button",
                                "expected": "签到成功",
                            }
                        ],
                    }
                ],
            },
            "pending_items": [],
            "confidence": 0.62,
            "notes": [],
        },
    )

    result = ExtractionResult.model_validate(normalized)
    test_case = result.document.test_cases[0]

    assert test_case.preconditions[0].kind.value == "account_state"
    assert test_case.preconditions[0].scope.value == "test_case"
    assert test_case.steps[0].kind == "assert"


def test_merge_requirement_draft_accepts_legacy_test_case_shapes():
    base = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        }
    )

    merged = merge_requirement_draft(
        base,
        {
            "test_cases": [
                {
                    "title": "legacy case",
                    "preconditions": [
                        {
                            "kind": "state",
                            "value": "用户当日未签到",
                        }
                    ],
                    "steps": [
                        {
                            "action": "点击签到按钮",
                            "target": "sign_in_button",
                            "expected": "签到成功",
                        }
                    ],
                }
            ]
        },
    )

    test_case = merged.test_cases[0]
    assert test_case.preconditions[0].kind.value == "account_state"
    assert test_case.preconditions[0].scope.value == "test_case"
    assert test_case.steps[0].kind == "assert"
    assert test_case.steps[0].scope == "test_case"

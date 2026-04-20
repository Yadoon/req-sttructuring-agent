from structuring.prompt import ExtractionToolResult
from structuring.schema import (
    AtomicActionPlanDraft,
    ActivityInfoDraft,
    BranchRuleDraft,
    DraftMetadata,
    PreconditionDraft,
    RequirementDraft,
    SourceFactDraft,
    RouteStepDraft,
    TestAssertionDraft,
    TestDataItemDraft,
    TestStepDraft,
    TestCaseDraft,
    TimeInfoDraft,
)


def test_requirement_draft_has_strict_subobjects():
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "metadata": {"project_id": "demo", "language": "zh-CN"},
            "activity": {"name": "monthly_checkin"},
            "time": {"start_time": "2026-04-01", "timezone": "Asia/Taipei"},
            "source_facts": [{"text": "active monthly start"}],
            "derived_logic": [],
            "test_cases": [
                {
                    "title": "basic case",
                    "preconditions": [
                        {
                            "kind": "current_location",
                            "scope": "test_case",
                            "value": "大厅",
                            "must_be_true": True,
                            "blocking": True,
                        }
                    ],
                    "steps": [
                        {
                            "kind": "navigate",
                            "scope": "test_case",
                            "action": "进入家园",
                            "target": "home_entry",
                            "must_be_true": True,
                            "blocking": True,
                            "notes": ["必须从大厅入口进入"],
                        }
                    ],
                    "test_data": [
                        {"name": "initial_gold", "value": 1000}
                    ],
                    "assertions": [
                        {
                            "kind": "state",
                            "scope": "test_case",
                            "target": "reward_status",
                            "expected_value": "collected",
                        }
                    ],
                }
            ],
            "atomic_action_plans": [
                {
                    "title": "home blessing execution path",
                    "start_state": "hall",
                    "entry_point": "home_entry",
                    "preconditions": [
                        {
                            "kind": "current_location",
                            "scope": "atomic_plan",
                            "value": "大厅",
                            "must_be_true": True,
                            "blocking": True,
                        }
                    ],
                    "route_steps": [
                        {
                            "kind": "navigate",
                            "action": "进入家园",
                            "target": "home_page",
                            "notes": ["必须从大厅进入"],
                        },
                        {
                            "kind": "click",
                            "action": "点击祈福按钮",
                            "target": "blessing_button",
                        },
                    ],
                    "branch_rules": [
                        {
                            "when": "元宝不足",
                            "then": "进入充值分支",
                            "reason": "二次祈福需要 500 元宝",
                        }
                    ],
                    "fallback_steps": [],
                    "expected_outcomes": ["祈福成功"],
                }
            ],
        }
    )

    assert isinstance(draft.metadata, DraftMetadata)
    assert isinstance(draft.activity, ActivityInfoDraft)
    assert isinstance(draft.time, TimeInfoDraft)
    assert isinstance(draft.source_facts[0], SourceFactDraft)
    assert isinstance(draft.test_cases[0], TestCaseDraft)
    assert isinstance(draft.test_cases[0].preconditions[0], PreconditionDraft)
    assert isinstance(draft.test_cases[0].steps[0], TestStepDraft)
    assert isinstance(draft.test_cases[0].test_data[0], TestDataItemDraft)
    assert isinstance(draft.test_cases[0].assertions[0], TestAssertionDraft)
    assert isinstance(draft.atomic_action_plans[0], AtomicActionPlanDraft)


def test_requirement_draft_metadata_rejects_extra_keys():
    try:
        RequirementDraft.model_validate(
            {
                "schema_version": "draft",
                "metadata": {
                    "project_id": "demo",
                    "language": "zh-CN",
                    "unexpected": "value",
                },
            }
        )
        assert False, "RequirementDraft should reject unexpected metadata keys"
    except Exception as exc:
        assert "unexpected" in str(exc)


def test_requirement_draft_preconditions_reject_extra_keys():
    try:
        RequirementDraft.model_validate(
            {
                "schema_version": "draft",
                "test_cases": [
                    {
                        "title": "basic case",
                        "preconditions": [
                            {
                                "kind": "current_location",
                                "scope": "test_case",
                                "value": "大厅",
                                "must_be_true": True,
                                "blocking": True,
                                "unexpected": "value",
                            }
                        ],
                    }
                ],
            }
        )
        assert False, "RequirementDraft should reject unexpected precondition keys"
    except Exception as exc:
        assert "unexpected" in str(exc)


def test_requirement_draft_steps_reject_extra_keys():
    try:
        RequirementDraft.model_validate(
            {
                "schema_version": "draft",
                "test_cases": [
                    {
                        "title": "basic case",
                        "steps": [
                            {
                                "kind": "navigate",
                                "scope": "test_case",
                                "action": "进入家园",
                                "target": "home_entry",
                                "must_be_true": True,
                                "blocking": True,
                                "unexpected": "value",
                            }
                        ],
                    }
                ],
            }
        )
        assert False, "RequirementDraft should reject unexpected step keys"
    except Exception as exc:
        assert "unexpected" in str(exc)


def test_requirement_draft_assertions_reject_extra_keys():
    try:
        RequirementDraft.model_validate(
            {
                "schema_version": "draft",
                "test_cases": [
                    {
                        "title": "basic case",
                        "assertions": [
                            {
                                "kind": "state",
                                "scope": "test_case",
                                "target": "reward_status",
                                "expected_value": "collected",
                                "unexpected": "value",
                            }
                        ],
                    }
                ],
            }
        )
        assert False, "RequirementDraft should reject unexpected assertion keys"
    except Exception as exc:
        assert "unexpected" in str(exc)


def test_atomic_action_plan_draft_is_structured():
    plan = AtomicActionPlanDraft.model_validate(
        {
            "title": "home blessing demo",
            "start_state": "hall",
            "entry_point": "home_entry",
            "preconditions": [
                {
                    "kind": "current_location",
                    "scope": "atomic_plan",
                    "value": "大厅",
                    "must_be_true": True,
                    "blocking": True,
                }
            ],
            "route_steps": [
                {
                    "kind": "navigate",
                    "action": "进入家园",
                    "target": "home_page",
                    "notes": ["必须从大厅入口进入"],
                }
            ],
            "branch_rules": [
                {
                    "when": "元宝不足",
                    "then": "进入充值分支",
                    "reason": "二次祈福需要 500 元宝",
                }
            ],
            "fallback_steps": [
                {
                    "kind": "navigate",
                    "action": "返回大厅",
                    "target": "hall_page",
                }
            ],
            "expected_outcomes": ["祈福成功"],
        }
    )

    assert isinstance(plan, AtomicActionPlanDraft)
    assert isinstance(plan.preconditions[0], PreconditionDraft)
    assert isinstance(plan.route_steps[0], RouteStepDraft)
    assert isinstance(plan.branch_rules[0], BranchRuleDraft)


def test_extraction_tool_result_document_uses_requirement_draft():
    schema = ExtractionToolResult.model_json_schema()

    assert schema["properties"]["document"]["$ref"] == "#/$defs/RequirementDraft"


def test_extraction_tool_result_mentions_pending_items_in_schema():
    schema = ExtractionToolResult.model_json_schema()

    assert "pending_items" in schema["properties"]


def test_extraction_prompt_mentions_preconditions():
    from structuring.prompt import build_extraction_prompt
    from structuring.protocol import PromptContext

    ctx = PromptContext.model_validate(
        {
            "skill_name": "gift_pack",
            "skill_spec": {"goal": "extract requirements"},
            "pending_items": [],
            "conversation_history": [{"role": "user", "content": "家园祈福"}],
            "similar_cases": [],
        }
    )
    messages = build_extraction_prompt(ctx)

    assert "Test cases must include structured preconditions" in messages[0]["content"]
    assert "entry path" in messages[0]["content"]
    assert "quality must be one of clear / ambiguous / conflicting / underspecified" in messages[0]["content"]

from structuring.schema import RequirementDocument


def test_requirement_document_validates_minimal_payload():
    payload = {
        "schema_version": "1.0",
        "metadata": {
            "project_id": "superfriday",
            "requirement_id": "REQ-001",
            "source_type": "jira",
            "source_uri": "jira://REQ-001",
            "language": "zh-CN",
            "generated_at": "2026-04-13T10:00:00+08:00",
        },
        "source_facts": [
            {
                "fact_id": "F-001",
                "fact_type": "rule",
                "text": "活动开启时可领取奖励",
                "evidence": [
                    {
                        "source_ref": "3.1.2.1",
                        "quote": "活动开启时可领取奖励",
                        "location": "section-3",
                    }
                ],
                "confidence": 0.95,
            }
        ],
        "derived_logic": [
            {
                "logic_id": "L-001",
                "logic_type": "validation",
                "name": "领取条件校验",
                "source_fact_ids": ["F-001"],
                "preconditions": ["活动已开启"],
                "rules": [{"when": "活动开启", "then": "允许领取"}],
                "state_changes": [{"field": "reward_status", "from": "none", "to": "collected"}],
                "exceptions": [],
                "confidence": 0.9,
            }
        ],
        "test_cases": [
            {
                "case_id": "TC-001",
                "title": "活动开启时领取奖励",
                "test_level": "ui",
                "priority": "P0",
                "type": "positive",
                "linked_logic_ids": ["L-001"],
                "preconditions": ["用户已登录"],
                "test_data": [{"name": "model", "value": "4.5.5"}],
                "steps": [
                    {
                        "step_id": "S-001",
                        "action_type": "click",
                        "action": "点击领取按钮",
                        "target": "btn_claim",
                        "expected": "按钮状态变为已领取",
                    }
                ],
                "assertions": [
                    {
                        "assert_type": "state",
                        "target": "reward_status",
                        "expected_value": "collected",
                    }
                ],
                "postconditions": ["奖励状态已更新"],
                "tags": ["reward", "happy_path"],
                "confidence": 0.92,
            }
        ],
        "coverage": {
            "covered_fact_ids": ["F-001"],
            "missing_fact_ids": [],
            "risk_notes": [],
        },
        "audit": {
            "issues": [],
        },
    }

    doc = RequirementDocument.model_validate(payload)

    assert doc.source_facts[0].fact_id == "F-001"
    assert doc.test_cases[0].steps[0].action_type.value == "click"
    assert doc.coverage is not None

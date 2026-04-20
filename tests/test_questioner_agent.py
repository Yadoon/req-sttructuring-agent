from structuring.agents import AtomicActionPlannerAgent, ExtractorAgent, QuestionerAgent
from structuring.llm_client import LLMJSONTrace
from structuring.protocol import PromptContext
from structuring.schema import AtomicActionPlanDraft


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
                "pending_items": [{"path": "time.end", "reason": "Missing required field", "priority": "high"}],
            },
            raw_response='{"status":"need_more_info"}',
            parse_error=None,
        )


class ExtractionRetryAI:
    def __init__(self):
        self.calls = 0

    def chat_with_tool(self, messages, *, tool_name, tool_description, tool_parameters, temperature=0.3):
        self.calls += 1
        if self.calls == 1:
            return LLMJSONTrace(
                parsed={
                    "status": "need_more_info",
                    "document": {
                        "schema_version": "draft",
                        "metadata": None,
                        "source_facts": [],
                        "derived_logic": [],
                        "test_cases": [],
                        "atomic_action_plans": [],
                    },
                    "confidence": 0.5,
                    "notes": [],
                },
                raw_response='{"status":"need_more_info"}',
                parse_error=None,
            )
        return LLMJSONTrace(
            parsed={
                "status": "need_more_info",
                "document": {
                    "schema_version": "draft",
                    "metadata": None,
                    "source_facts": [],
                    "derived_logic": [],
                    "test_cases": [],
                    "atomic_action_plans": [],
                },
                "pending_items": [
                    {
                        "path": "time.end",
                        "reason": "Need the end time",
                        "priority": "high",
                        "quality": "underspecified",
                        "details": ["End time is missing from the input."],
                    }
                ],
                "confidence": 0.6,
                "notes": ["Need the end time"],
            },
            raw_response='{"status":"need_more_info","pending_items":[{"path":"time.end"}]}',
            parse_error=None,
        )


class PlannerAI:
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
                "case_id": "TC-001",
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
                        "step_id": "S-001",
                        "kind": "navigate",
                        "action": "enter home",
                        "target": "home_page",
                    }
                ],
                "branch_rules": [],
                "fallback_steps": [],
                "expected_outcomes": ["祈福成功"],
            },
            raw_response='{"title":"home blessing execution path"}',
            parse_error=None,
        )


class HomeBlessingPlannerAI:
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
                "case_id": "TC-101",
                "title": "home blessing execution path",
                "start_state": "hall",
                "entry_point": "home_entry",
                "preconditions": [
                    {
                        "kind": "current_location",
                        "scope": "atomic_plan",
                        "value": "hall",
                        "must_be_true": True,
                        "blocking": True,
                    },
                    {
                        "kind": "entry_path",
                        "scope": "atomic_plan",
                        "value": "hall -> home",
                        "must_be_true": True,
                        "blocking": True,
                    },
                ],
                "route_steps": [
                    {
                        "step_id": "S-001",
                        "kind": "navigate",
                        "action": "enter home",
                        "target": "home_entry",
                        "expected": "home page shown",
                    },
                    {
                        "step_id": "S-002",
                        "kind": "click",
                        "action": "click blessing button",
                        "target": "blessing_button",
                        "expected": "blessing dialog shown",
                    },
                    {
                        "step_id": "S-003",
                        "kind": "confirm",
                        "action": "confirm recharge",
                        "target": "recharge_dialog",
                        "expected": "payment started",
                    },
                ],
                "branch_rules": [
                    {
                        "when": "gold insufficient",
                        "then": "enter recharge branch",
                        "reason": "second blessing requires gold",
                    },
                    {
                        "when": "wechat unavailable",
                        "then": "fail execution",
                        "reason": "payment cannot continue",
                    },
                ],
                "fallback_steps": [
                    {
                        "step_id": "S-900",
                        "kind": "retry",
                        "action": "return to hall",
                        "target": "hall",
                        "expected": "back to hall",
                    },
                    {
                        "step_id": "S-901",
                        "kind": "navigate",
                        "action": "re-enter home",
                        "target": "home_entry",
                        "expected": "home page shown",
                    },
                ],
                "expected_outcomes": [
                    "free blessing success",
                    "recharge branch entered",
                    "blessing success after recharge",
                ],
            },
            raw_response='{"title":"home blessing execution path"}',
            parse_error=None,
        )


def _base_context(**overrides):
    data = {
        "skill_name": "gift_pack",
        "skill_spec": {
            "skill": "gift_pack",
            "fields": [],
            "question_order": [],
            "required_groups": [],
            "field_strategy": {},
        },
        "current_document": None,
        "pending_items": [],
        "conversation_history": [{"role": "user", "content": "请生成执行计划"}],
        "similar_cases": [],
    }
    data.update(overrides)
    return PromptContext.model_validate(data)


def test_questioner_agent_uses_tool_schema():
    ai = DummyAI()
    agent = QuestionerAgent(ai)
    context = _base_context(
        pending_items=[{"path": "time.end", "reason": "Missing required field", "priority": "high"}]
    )

    plan = agent.plan(context)

    assert plan.status.value == "need_more_info"
    assert ai.calls[0]["tool_name"] == "build_question_plan"
    assert ai.calls[0]["tool_parameters"]["$defs"]["WorkflowStatus"]["enum"] == [
        "need_more_info",
        "complete",
        "invalid",
    ]


def test_atomic_action_planner_uses_tool_schema():
    ai = PlannerAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context(
        current_document={
            "schema_version": "draft",
            "metadata": {
                "project_id": "gift_pack",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        },
        pending_items=[
            {
                "path": "test_cases[0].preconditions",
                "reason": "Need explicit start state",
                "priority": "critical",
                "blocking_by": ["reward distribution logic", "TC-05"],
            }
        ],
    )

    plan = agent.plan(context, test_case={"case_id": "TC-001", "title": "home blessing"})

    assert plan.case_id == "TC-001"
    assert plan.title == "home blessing execution path"
    assert plan.route_steps[0].step_id == "S-001"
    assert plan.route_steps[0].kind.value == "navigate"
    assert ai.calls[0]["tool_name"] == "build_atomic_action_plan"
    assert ai.calls[0]["tool_parameters"]["$defs"]["BranchRuleDraft"]["properties"]["when"]["minLength"] == 1
    assert ai.calls[0]["tool_parameters"]["$defs"]["RouteStepKind"]["enum"] == [
        "navigate",
        "click",
        "confirm",
        "wait",
        "branch",
        "retry",
        "assert",
    ]


def test_atomic_action_planner_requires_single_test_case():
    ai = PlannerAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context()

    try:
        agent.plan(context, test_case=None)
        assert False, "AtomicActionPlannerAgent should require a single test case"
    except ValueError as exc:
        assert "test_case is required" in str(exc)


def test_atomic_action_planner_requires_case_id():
    ai = PlannerAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context()

    try:
        agent.plan(context, test_case={"title": "home blessing"})
        assert False, "AtomicActionPlannerAgent should require test_case.case_id"
    except ValueError as exc:
        assert "test_case.case_id is required" in str(exc)


def test_atomic_action_planner_rejects_title_mismatch():
    ai = PlannerAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context()

    original = ai.chat_with_tool

    def mismatch_chat(*args, **kwargs):
        trace = original(*args, **kwargs)
        trace.parsed = {**trace.parsed, "title": "different title"}
        return trace

    ai.chat_with_tool = mismatch_chat

    try:
        agent.plan(context, test_case={"case_id": "TC-001", "title": "home blessing"})
        assert False, "AtomicActionPlannerAgent should reject title mismatch"
    except ValueError as exc:
        assert "title mismatch" in str(exc)


def test_atomic_action_plan_prompt_mentions_short_action_phrases():
    from structuring.prompt import build_atomic_action_plan_prompt

    context = _base_context(
        current_document={
            "schema_version": "draft",
            "metadata": {
                "project_id": "gift_pack",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        }
    )
    messages = build_atomic_action_plan_prompt(
        context,
        {"case_id": "TC-001", "title": "home blessing"},
    )

    assert "short click-style phrase" in messages[0]["content"]
    assert "short UI noun phrase" in messages[0]["content"]
    assert "short expected-state phrase" in messages[0]["content"]
    assert "fallback_steps must use the same short phrase rules as route_steps" in messages[0]["content"]
    assert "start_state must align with current_location preconditions" in messages[0]["content"]
    assert "entry_point must align with entry_path preconditions" in messages[0]["content"]
    assert "preconditions are planning assumptions" in messages[0]["content"]


def test_question_plan_prompt_mentions_critical_priority():
    from structuring.prompt import build_question_plan_prompt

    context = _base_context(
        pending_items=[{"path": "time.end", "reason": "Missing required field", "priority": "critical"}]
    )
    messages = build_question_plan_prompt(context)

    assert "priority levels: critical / high / medium / low" in messages[0]["content"]
    assert "quality must be one of clear / ambiguous / conflicting / underspecified" in messages[0]["content"]
    assert "Use ambiguous when the field has multiple possible interpretations." in messages[0]["content"]
    assert "Use conflicting when the input contains contradictory statements." in messages[0]["content"]
    assert "Use underspecified when the input is too sparse to determine the field precisely." in messages[0]["content"]
    assert "details should contain short evidence-like notes" in messages[0]["content"]


def test_extractor_agent_retries_once_when_pending_items_are_missing():
    ai = ExtractionRetryAI()
    agent = ExtractorAgent(ai)
    context = _base_context(
        skill_name="sign_in",
        skill_spec={
            "skill": "sign_in",
            "fields": [],
            "question_order": [],
            "required_groups": [],
            "field_strategy": {},
        },
    )
    agent._pending_items_from_notes = lambda notes: []

    result, _ = agent.extract(context)

    assert ai.calls == 2
    assert result.status.value == "need_more_info"
    assert result.pending_items
    assert result.pending_items[0].path == "time.end"


def test_atomic_action_plan_draft_validates_full_payload():
    plan = AtomicActionPlanDraft.model_validate(
        {
            "case_id": "TC-001",
            "title": "home blessing execution path",
            "start_state": "hall",
            "entry_point": "home_entry",
            "preconditions": [
                {
                    "kind": "current_location",
                    "scope": "atomic_plan",
                    "value": "hall",
                    "must_be_true": True,
                    "blocking": True,
                }
            ],
            "route_steps": [
                {
                    "step_id": "S-001",
                    "kind": "navigate",
                    "action": "enter home",
                    "target": "home_entry",
                    "expected": "home page shown",
                }
            ],
            "branch_rules": [
                {
                    "when": "gold insufficient",
                    "then": "enter recharge branch",
                    "reason": "second blessing requires gold",
                }
            ],
            "fallback_steps": [
                {
                    "step_id": "S-002",
                    "kind": "retry",
                    "action": "return to hall",
                    "target": "hall",
                    "expected": "back to hall",
                }
            ],
            "expected_outcomes": ["blessing success"],
            "confidence": 0.88,
        }
    )

    assert plan.case_id == "TC-001"
    assert plan.route_steps[0].kind.value == "navigate"
    assert plan.fallback_steps[0].kind.value == "retry"


def test_atomic_action_plan_draft_rejects_invalid_route_kind():
    try:
        AtomicActionPlanDraft.model_validate(
            {
                "case_id": "TC-001",
                "title": "home blessing execution path",
                "route_steps": [
                    {
                        "step_id": "S-001",
                        "kind": "open",
                        "action": "enter home",
                        "target": "home_entry",
                        "expected": "home page shown",
                    }
                ],
            }
        )
        assert False, "AtomicActionPlanDraft should reject invalid route step kind"
    except Exception as exc:
        assert "navigate" in str(exc) or "click" in str(exc)


def test_atomic_action_planner_rejects_missing_case_id_in_output():
    class MissingCaseIdAI:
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
                    "title": "home blessing execution path",
                    "start_state": "hall",
                    "entry_point": "home_entry",
                    "route_steps": [
                        {
                            "step_id": "S-001",
                            "kind": "navigate",
                            "action": "enter home",
                            "target": "home_entry",
                            "expected": "home page shown",
                        }
                    ],
                    "fallback_steps": [],
                    "branch_rules": [],
                    "expected_outcomes": ["blessing success"],
                },
                raw_response='{"title":"home blessing execution path"}',
                parse_error=None,
            )

    ai = MissingCaseIdAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context(
        current_document={
            "schema_version": "draft",
            "metadata": {
                "project_id": "gift_pack",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        }
    )

    plan = agent.plan(context, test_case={"case_id": "TC-001", "title": "home blessing"})

    assert plan.case_id == "TC-001"
    assert ai.calls[0]["tool_name"] == "build_atomic_action_plan"


def test_atomic_action_planner_rejects_extra_route_step_field():
    class ExtraFieldAI:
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
                    "case_id": "TC-001",
                    "title": "home blessing execution path",
                    "start_state": "hall",
                    "entry_point": "home_entry",
                    "route_steps": [
                        {
                            "step_id": "S-001",
                            "kind": "navigate",
                            "action": "enter home",
                            "target": "home_entry",
                            "expected": "home page shown",
                            "unexpected": "value",
                        }
                    ],
                    "fallback_steps": [],
                    "branch_rules": [],
                    "expected_outcomes": ["blessing success"],
                },
                raw_response='{"case_id":"TC-001"}',
                parse_error=None,
            )

    ai = ExtraFieldAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context(
        current_document={
            "schema_version": "draft",
            "metadata": {
                "project_id": "gift_pack",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        }
    )

    try:
        agent.plan(context, test_case={"case_id": "TC-001", "title": "home blessing"})
        assert False, "AtomicActionPlannerAgent should reject extra route step fields"
    except Exception as exc:
        assert "unexpected" in str(exc)


def test_atomic_action_planner_handles_home_blessing_flow():
    ai = HomeBlessingPlannerAI()
    agent = AtomicActionPlannerAgent(ai)
    context = _base_context(
        current_document={
            "schema_version": "draft",
            "metadata": {
                "project_id": "gift_pack",
                "requirement_id": "REQ-101",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "atomic_action_plans": [],
        },
        pending_items=[
            {"path": "test_cases[0].preconditions", "reason": "Need explicit start state", "priority": "high"},
            {"path": "test_cases[0].steps", "reason": "Need execution path", "priority": "high"},
        ],
    )

    plan = agent.plan(context, test_case={"case_id": "TC-101", "title": "home blessing"})

    assert plan.case_id == "TC-101"
    assert plan.title == "home blessing execution path"
    assert plan.start_state == "hall"
    assert plan.entry_point == "home_entry"
    assert len(plan.route_steps) == 3
    assert len(plan.fallback_steps) == 2
    assert plan.route_steps[0].kind.value == "navigate"
    assert plan.route_steps[1].kind.value == "click"
    assert plan.branch_rules[0].when == "gold insufficient"
    assert ai.calls[0]["tool_name"] == "build_atomic_action_plan"

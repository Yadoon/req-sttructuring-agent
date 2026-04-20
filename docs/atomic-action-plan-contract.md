# Atomic Action Plan Contract

`AtomicActionPlanDraft` is the execution-path contract between `TestCaseDraft` and downstream device automation.
It is meant for callers that need a stable, linear plan rather than device-level primitives.

## Call Shape

- Input:
  - `current_document: RequirementDraft`
  - `test_case: TestCaseDraft`
  - `pending_items: list[PendingItem]`
- Output:
  - `AtomicActionPlanDraft`

## Required Call Rules

- Only one `test_case` may be passed.
- `test_case.case_id` is required.
- `test_case.title` is required.
- The returned `case_id` must match `test_case.case_id`.
- The returned `title` must match `test_case.title`, or `"{title} execution path"`.

## Semantic Rules

- `start_state` describes where execution begins.
- `entry_point` describes which UI entry is used.
- `preconditions` are planning assumptions, not planner-side hard gates.
- `route_steps` is the main linear path.
- `fallback_steps` is the fallback path.
- `branch_rules` keeps business and environment branches as rules, not a tree.
- `expected_outcomes` describes the expected results after execution.

## Route Step Rules

- `step_id` should be stable and unique within the plan.
- `kind` must be one of:
  - `navigate`
  - `click`
  - `confirm`
  - `wait`
  - `branch`
  - `retry`
  - `assert`
- `action` must be a short click-style phrase.
- `target` must be a short UI noun phrase.
- `expected` must be a short expected-state phrase.

## What Not To Send

- Do not send device coordinates.
- Do not send xpath.
- Do not send tap/swipe primitives.
- Do not send multiple test cases.
- Do not rely on the planner to validate preconditions as hard gates.

## Typical Flow

1. Build `RequirementDraft` from extraction.
2. Pick one `TestCaseDraft`.
3. Call the atomic action planner with that case.
4. Consume `AtomicActionPlanDraft` in downstream automation.
5. Let downstream decide whether to fail, retry, or execute fallback.

## Example

- `current_document`: current draft requirement
- `test_case.case_id`: `TC-001`
- `test_case.title`: `home blessing`
- output:
  - `case_id: TC-001`
  - `title: home blessing execution path`
  - `start_state: hall`
  - `entry_point: home_entry`
  - `route_steps`: enter home, click blessing button, confirm recharge
  - `fallback_steps`: return to hall, re-enter home, wait for payment callback

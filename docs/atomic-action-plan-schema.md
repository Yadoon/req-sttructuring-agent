# Atomic Action Plan Schema

`AtomicActionPlanDraft` is the execution-path layer between `TestCaseDraft` and device-level automation.
It describes how to execute a scenario at a UI-path level, not how to drive the device directly.

## Purpose

- Keep execution planning linear and stable for demo scenarios.
- Preserve business and environment branches without expanding them into a tree.
- Provide a clean contract for downstream services that will convert the plan into atomic device actions.

## Inputs

- `current_document`: the current `RequirementDraft`
- `test_case`: one `TestCaseDraft`
- `pending_items`: current unresolved or unconfirmed items

## Output

- one `AtomicActionPlanDraft`

## Field Contract

- `case_id`
  - Required.
  - Must match `test_case.case_id`.

- `title`
  - Required.
  - Must match `test_case.title`, or `"{title} execution path"`.

- `start_state`
  - The execution start state.
  - Must align with `current_location` preconditions.

- `entry_point`
  - The UI entry used to reach the feature.
  - Must align with `entry_path` preconditions.

- `preconditions`
  - Planning assumptions.
  - They describe the expected starting context, but they are not hard validation gates inside the planner.
  - If they are not satisfied at runtime, the downstream executor should fail or choose a fallback.

- `route_steps`
  - The main linear execution path.
  - Each step is a UI-path step, not a device primitive.
  - Each step uses:
    - `step_id`
    - `kind`
    - `action`
    - `target`
    - `expected`

- `branch_rules`
  - Business branches and environment branches.
  - Keep them as rules, do not expand them into a tree in the demo version.

- `fallback_steps`
  - Recovery or retry path.
  - Use the same short-phrase rules as `route_steps`.

- `expected_outcomes`
  - The expected results after the plan completes.

- `confidence`
  - Planner confidence in the generated plan.

## RouteStepKind

The current allowed values are:

- `navigate`
- `click`
- `confirm`
- `wait`
- `branch`
- `retry`
- `assert`

## Prompt Rules

The planner prompt should enforce the following:

- Only one `test_case` is allowed.
- `case_id` must be preserved.
- `start_state` and `entry_point` must align with the corresponding preconditions.
- `preconditions` are assumptions, not planner-side hard gates.
- `action` must be a short click-style phrase.
- `target` must be a short UI noun phrase.
- `expected` must be a short expected-state phrase.
- `fallback_steps` must follow the same phrase rules as `route_steps`.
- Do not emit device coordinates, xpath, tap/swipe details, or other device-level primitives.

## Example

For a home blessing scenario:

- `start_state`: `hall`
- `entry_point`: `home_entry`
- `route_steps`:
  - enter home
  - click blessing button
  - confirm recharge
  - return and click blessing again
- `fallback_steps`:
  - return to hall
  - re-enter home
  - wait for payment callback

This keeps the model output stable while still leaving room for downstream expansion.

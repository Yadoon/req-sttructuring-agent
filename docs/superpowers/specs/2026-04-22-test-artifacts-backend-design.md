# Test Artifacts Backend Design

## Goal

Add a backend-only resource layer for the current session's test artifacts so the frontend can later:

- query test cases and atomic action plans for a session
- ask the backend to generate or complete plans for selected cases
- export selected cases and plans as JSON

This design keeps the current `RequirementDraft` and `AtomicActionPlanDraft` schemas intact. It does not introduce a second object model for test artifacts. It only adds session-scoped endpoints that read and write the existing session document.

## Scope

This change covers backend behavior only.

In scope:

- read session `test_cases` and `atomic_action_plans`
- generate or complete plans for selected `case_id` values
- persist generated plans back into the session document
- export selected test cases and plans as JSON
- add logs and tests around the new flow

Out of scope:

- frontend modal, table, checkbox, and download UI
- changing the existing `RequirementDraft` or `AtomicActionPlanDraft` shapes
- changing the existing `suggest-final` flow

## Proposed Endpoints

### 1. Query current test artifacts

`GET /sessions/{session_id}/test-artifacts`

Purpose:

- return the current session's test cases and atomic action plans
- provide enough metadata for the frontend to render a table and show plan presence

Suggested response shape:

```json
{
  "session_id": "sess_xxx",
  "status": "need_more_info",
  "document_summary": {
    "present": true,
    "schema_version": "draft",
    "activity": true,
    "checkin": false,
    "time": true,
    "eligibility": false,
    "participation": false,
    "source_facts": 14,
    "derived_logic": 3,
    "test_cases": 6,
    "atomic_action_plans": 2
  },
  "test_cases": [
    {
      "case_id": "TC-001",
      "title": "签到成功",
      "test_level": "ui",
      "priority": "P1",
      "type": "positive",
      "plan_present": true,
      "plan_id": "AP-001",
      "plan_title": "签到成功 execution path"
    }
  ],
  "atomic_action_plans": [
    {
      "plan_id": "AP-001",
      "case_id": "TC-001",
      "title": "签到成功 execution path",
      "start_state": "start",
      "entry_point": "start",
      "route_steps": [],
      "branch_rules": [],
      "fallback_steps": [],
      "expected_outcomes": []
    }
  ]
}
```

Behavior:

- if the session does not exist, return 404
- if the session exists but has no `document`, return empty lists with a clear summary
- if a test case has no matching plan, mark `plan_present=false`
- the endpoint is read-only

### 2. Generate plans for selected cases

`POST /sessions/{session_id}/test-plans`

Purpose:

- generate or complete atomic action plans for the selected `case_id` values
- write the resulting plans back into `context.document.atomic_action_plans`
- persist the session immediately after successful generation

Suggested request shape:

```json
{
  "case_ids": ["TC-001", "TC-002"]
}
```

Suggested response shape:

```json
{
  "session_id": "sess_xxx",
  "status": "updated",
  "generated_case_ids": ["TC-001"],
  "skipped_case_ids": ["TC-002"],
  "failed_case_ids": [],
  "atomic_action_plans": [
    {
      "plan_id": "AP-001",
      "case_id": "TC-001",
      "title": "签到成功 execution path"
    }
  ],
  "document_summary": {
    "present": true,
    "atomic_action_plans": 3
  }
}
```

Behavior:

- validate that every requested `case_id` exists in the current session document
- for each selected case, call `AtomicActionPlannerAgent.plan(...)`
- write the generated plan into `context.document.atomic_action_plans`
- if a case already has a matching plan, skip it by default
- if one case fails, return partial success rather than discarding all generated plans
- persist after successful writes

Plan matching rule:

- `case_id` is the primary join key
- if the planner returns a `plan_id`, keep it
- if it omits `plan_id`, assign one during backend completion

### 3. Export selected cases and plans

`POST /sessions/{session_id}/test-artifacts/export`

Purpose:

- export only the user-selected test cases and their matching plans
- return JSON suitable for download

Suggested request shape:

```json
{
  "case_ids": ["TC-001", "TC-002"]
}
```

Suggested response shape:

```json
{
  "session_id": "sess_xxx",
  "exported_at": "2026-04-22T14:00:00+08:00",
  "test_cases": [
    {
      "case_id": "TC-001",
      "title": "签到成功",
      "test_level": "ui",
      "priority": "P1",
      "type": "positive"
    }
  ],
  "atomic_action_plans": [
    {
      "plan_id": "AP-001",
      "case_id": "TC-001",
      "title": "签到成功 execution path"
    }
  ]
}
```

Behavior:

- export is read-only
- export must not mutate session state
- exported data is filtered by the requested `case_ids`
- if a requested `case_id` has no plan yet, return the case in `test_cases`, omit the missing plan from `atomic_action_plans`, and include the id in `skipped_case_ids`

## Backend Data Flow

### Query flow

1. API receives `session_id`
2. Load `StructuredConversation` from `session_store`
3. Read `convo._coordinator.context.document`
4. Normalize test cases and plans into response rows
5. Return a table-friendly payload

### Plan generation flow

1. API receives `session_id` and a list of `case_id` values
2. Load the session
3. Resolve each selected `case_id` against `context.document.test_cases`
4. For each case, call `AtomicActionPlannerAgent.plan(context, test_case)`
5. Merge the new plan into `context.document.atomic_action_plans`
6. Update `context.pending_items` if needed
7. Persist session to disk
8. Return the generated and skipped items

### Export flow

1. API receives `session_id` and a list of `case_id` values
2. Load the session
3. Resolve selected cases
4. Collect matching plans by `case_id`
5. Return a filtered JSON payload

## Implementation Notes

- Reuse existing schemas:
  - `RequirementDraft`
  - `TestCaseDraft`
  - `AtomicActionPlanDraft`
- Reuse existing planner:
  - `AtomicActionPlannerAgent`
- Reuse existing session persistence:
  - `session_to_payload(...)`
  - `save_session_payload(...)`
- Keep the API layer responsible for persistence, not the planner
- Keep generation and export separate so read-only operations do not mutate state

## Error Handling

- `404` if the session does not exist
- `400` if `case_ids` is empty or contains unknown ids
- `400` if the session has no document yet
- for plan generation:
  - if one case fails, keep already generated plans and report partial success
  - if the entire request is invalid, fail fast before calling the planner
- for export:
  - return only the requested subset
  - do not invent missing plans

## Logging

Add boundary logs at:

- query entry and exit
- plan generation entry, per-case planning, merge, and persist
- export entry and exit

Logs should summarize counts and ids, not dump the full JSON document.

## Testing

Add tests for:

- query endpoint returns table-friendly `test_cases` and `atomic_action_plans`
- plan generation writes plans back into the session document and persists them
- export endpoint returns only selected cases and plans
- duplicate `case_id` handling is deterministic
- unknown `case_id` returns a clear error
- a restarted session still contains generated plans after persistence

Recommended minimal test split:

- API contract tests for the three endpoints
- planner unit test with a stub AI client
- persistence test for generated plans surviving reload

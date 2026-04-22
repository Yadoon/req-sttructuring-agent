# Test Case Backfill Design

**Goal:** Add a session-scoped backend flow that generates additional test cases from the current requirement document, merges the new cases and their atomic action plans back into the session, and persists the updated session state.

**Context:** The project already has a structured conversation session model, session persistence, `test-artifacts` query/export endpoints, and a `generate_test_plans` endpoint that fills atomic action plans for existing cases. The missing capability is a backfill path that can create new test cases when the session document has no usable `case_id` list yet.

**Decision:** Implement a dedicated backend endpoint for test case backfill. The endpoint will not take `case_ids`. It will inspect the current session document, generate a small batch of candidate test cases from the current requirement content, generate atomic action plans for those cases when applicable, merge the results into the existing document, and persist the session.

## Problem Statement

The current test artifact flow can:

- query existing test cases and atomic action plans
- generate plans for selected existing cases
- export the artifacts as JSON

It cannot create new test cases when the current document is still sparse or contains no pre-existing `case_id` entries. In the current workflow, that means test artifact coverage can stall until the model happens to produce test cases during the initial extraction round.

## Proposed API

Add a new session-scoped endpoint:

- `POST /sessions/{session_id}/test-cases/backfill`

Request body:

```json
{
  "count": 3,
  "strictness": "balanced",
  "include_logic": true
}
```

Notes:

- `count` is optional and defaults to a small number such as `3`
- `strictness` is optional and can reuse the same vocabulary as `suggest-final`
- `include_logic` controls whether atomic action plans are generated for the new cases
- no `case_ids` input is required or accepted

Response body:

```json
{
  "session_id": "sess_xxx",
  "status": "updated",
  "generated_case_ids": ["TC-001", "TC-002"],
  "skipped_case_ids": [],
  "failed_case_ids": [],
  "test_cases": [...],
  "atomic_action_plans": [...],
  "document_summary": {...}
}
```

## Architecture

The implementation should reuse the existing session and document pipeline instead of introducing a separate artifact store.

The flow is:

1. Read the current session from `session_store`.
2. Extract the current requirement document from the session context.
3. Ask the structuring engine to generate candidate test cases from that document.
4. Normalize and assign stable `case_id` values when the model leaves them empty.
5. Generate atomic action plans for the new cases when `include_logic` is enabled.
6. Merge the generated test cases and plans back into the session document.
7. Update the coordinator context.
8. Persist the session payload to disk.

## Merge Rules

The merge behavior should be deterministic:

- If a generated test case has no `case_id`, the backend assigns the next stable `TC-xxx` identifier.
- If a generated test case has a `case_id` that already exists in the document, the new case replaces the existing case with the same `case_id`.
- If a generated atomic action plan has no `plan_id`, the backend assigns the next stable `AP-xxx` identifier.
- If a generated plan matches an existing `case_id`, it replaces the existing plan for that case.
- Unrelated existing cases and plans must remain untouched.

The merge should preserve the session's current document as the source of truth. The backfill operation only appends or updates the test artifact sections.

## Data Flow

### Input

- session ID
- generation strategy parameters

### Processing

- load current document
- derive a prompt context from the current session content
- generate candidate test cases
- merge new cases into `document.test_cases`
- optionally generate matching atomic action plans
- merge new plans into `document.atomic_action_plans`
- persist session

### Output

- generated case IDs
- skipped or failed case IDs
- updated artifact lists
- summary of the merged document

## Error Handling

The endpoint should fail fast with clear messages for:

- unknown session ID
- missing session document
- invalid generation parameters
- generation failure from the structuring layer

If the generation produces incomplete test cases:

- the backend should normalize what it can
- assign missing stable IDs
- keep the session merge deterministic
- record failures in the response instead of silently discarding them

The backfill flow should not delete existing test cases or plans.

## Persistence

Persistence should happen after the merge succeeds:

- update `session_store[session_id]`
- write the updated session payload to `data/sessions/<session_id>.json`

This preserves the current restart behavior and keeps the new backfilled artifacts available after backend restarts.

## Testing Plan

Add tests for:

- request model validation for the new backfill endpoint
- generation from a document with no pre-existing `case_id`
- stable ID assignment for generated test cases and plans
- merge behavior when the document already contains test cases
- persistence after backfill
- API envelope shape for success and failure responses

## Non-Goals

- Do not change the existing first-turn extraction flow
- Do not require `case_ids` input for backfill
- Do not redesign the persistence format
- Do not create a separate artifact repository
- Do not add a UI redesign beyond the new backend capability unless needed later

## Open Question

Whether the backfill endpoint should also emit a follow-up message into the conversation history is left open for implementation. The default assumption for this design is no new assistant message is required; the operation is a backend mutation on the current session document.

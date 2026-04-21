# Smart Completion Design

## Goal

Introduce an LLM-backed "smart completion" flow that takes the current structured draft document from a session and produces a final candidate document in one pass.

The feature is not a follow-up question flow.
It is a model-driven completion flow:

- Input: current draft `document`
- Output: a final candidate `suggested_document`
- User action: accept or reject the candidate

## Core Principle

The session already contains a structured draft object that includes:

- confirmed facts
- uncertain facts
- conflicting items
- derived logic
- draft test artifacts

That draft object is the only primary input for smart completion.

We do not rebuild a separate intermediate input schema from raw chat history.
We do not split smart completion into two independent end goals.
We complete the current draft toward the final schema.

## Scope

Smart completion supports three completion preferences:

- `requirement`
- `test`
- `all`

These scopes only influence completion focus.
They do not define separate output products.

The output is always a single final candidate document.

## Input Contract

The backend should send the model:

- `document`: the current structured draft object
- `scope`
- `strictness`
- `include_test_cases`
- `include_logic`

Optional control metadata:

- `session_id`
- `current_stage`
- `round`
- `max_rounds`

The draft document is the main payload.
All other fields are control signals.

## Output Contract

The model must return a structured JSON payload with:

- `status`
- `suggested_document`
- `diff_summary`
- `remaining_gaps`
- `confidence`
- `notes`
- `assumptions`

The API response should also include:

- `session_id`
- `current_stage`
- `suggestion_id`
- `current_document`
- `llm_raw_response`
- `llm_parse_error`

## Behavior

### Smart Completion

`POST /sessions/{session_id}/suggest-final`:

- reads the current draft document from the session
- builds an LLM prompt from that draft
- asks the model to produce a final candidate
- validates the returned JSON and schema
- computes diffs and remaining gaps
- stores the result in `suggestion_cache`
- returns the candidate to the frontend

This endpoint does not mutate the active session document.

### Apply Suggestion

`POST /sessions/{session_id}/apply-suggestion`:

- accepts a `suggestion_id` or a raw `suggested_document`
- merges the candidate into the active draft
- recalculates pending items
- persists the updated session

This endpoint applies user-confirmed completion.
It does not re-run the model.

## Prompt Strategy

The prompt should be simple and stable:

- the current draft document is the primary context
- the model is told that it is completing a final schema
- the model is told not to continue question/answer behavior
- the model is told to preserve uncertainty in `remaining_gaps`
- the model is told to avoid inventing facts

### Important Rules

- Do not ask follow-up questions
- Do not invent facts
- Do not split the problem into separate final products
- Do not convert uncertain items into confirmed facts
- Do not generate tests from ambiguous requirement facts as if they were confirmed
- Keep one final candidate document

## Suggested Model Output Semantics

### `suggested_document`

The completed candidate document aligned to the final schema.

### `diff_summary`

Machine-readable summary of what changed:

- filled fields
- added sections
- updated values
- removed draft-shaped content

### `remaining_gaps`

Only the unresolved items that still matter for final correctness.

Examples:

- missing timezone
- ambiguous eligibility
- unresolved boundary condition

### `confidence`

One overall score reflecting the candidate quality.

### `assumptions`

Model inferences that were used to complete the candidate.
These should be explicit and reviewable.

## Validation Layers

The backend should validate smart completion in three layers:

1. JSON parse validity
2. final schema validity
3. business semantics validity

If validation fails, the response should still be structured:

- `status = invalid`
- `llm_parse_error` or validation notes should be returned
- the frontend should be able to display the failure reason

## Session Cache

Store smart completion candidates in `SharedContext.suggestion_cache`.

Suggested cache shape:

```json
{
  "sug_xxx": {
    "scope": "all",
    "status": "suggested",
    "confidence": 0.87,
    "created_at": "2026-04-21T12:00:00Z",
    "current_document": {},
    "suggested_document": {},
    "diff_summary": [],
    "remaining_gaps": [],
    "notes": [],
    "assumptions": []
  }
}
```

This enables:

- repeated candidate generation
- user acceptance
- version comparison later

## Backend Changes

### `src/structuring/__init__.py`

Add or extend:

- `suggest_final(...)`
- `apply_suggestion(...)`
- internal prompt-building helpers
- internal validation helpers
- internal diff helpers
- cache helpers

### `src/structuring/prompt.py`

Add a dedicated suggestion prompt builder.

The prompt builder should:

- accept the draft document directly
- accept scope and strictness
- emit a single model request payload

### `src/api/server.py`

Keep the existing endpoints:

- `POST /sessions/{session_id}/suggest-final`
- `POST /sessions/{session_id}/apply-suggestion`

These routes should call the engine completion logic.

### `src/api/coordinator.py`

Keep session memory in the shared context.
Add or retain:

- `suggestion_cache`

## Frontend Changes

The frontend already has a smart completion entry point.
It should continue to:

- call `suggest-final`
- render the candidate panel
- show `current_document`
- show `suggested_document`
- show `diff_summary`
- show `remaining_gaps`
- allow `apply-suggestion`

No additional user-facing question flow is needed.

## Testing Plan

Add tests for:

- successful smart completion
- invalid JSON response handling
- schema validation failure handling
- suggestion caching
- applying a cached suggestion
- compatibility with existing conversation flows

## Non-Goals

This feature does not:

- replace the conversational refinement flow
- introduce a second final product for tests
- require a new intermediate input schema
- depend on raw chat history as the primary input

## Final Definition

Smart completion is a single model call that takes the current draft document and produces a final candidate document for review and application.

The draft document is the source of truth for completion.
The user remains in control of acceptance.


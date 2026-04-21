# Session State Machine Design

## Background

The current structured requirement workflow mixes two concerns:

- requirement extraction and confirmation
- session lifecycle management

This makes the meaning of actions like `close` and `archive` ambiguous, and it also makes demo debugging expensive because sessions disappear when the backend restarts.

This design separates workflow state from lifecycle state and keeps `close` as a logical delete instead of a hard delete.

## Goals

- Keep the current requirement and test confirmation flow intact.
- Make `close` mean "remove from the active workspace" rather than "physically delete".
- Keep `archive` distinct from `close`.
- Support session persistence so backend restarts do not lose test data.
- Keep the design small enough for the current demo phase.

## State Model

The session state is split into two layers:

### Workflow State

Workflow state describes where the requirement itself is in the structured extraction flow.

- `start`
- `draft_requirement`
- `need_more_info`
- `confirm_requirement`
- `draft_test`
- `confirm_test`
- `suggested`

### Lifecycle State

Lifecycle state describes how the session appears in the UI and how it is retained on disk.

- `open`
- `closed`
- `archived`
- `deleted`

## Workflow States

### `start`

Initial state for a newly created session.

### `draft_requirement`

The system has started extracting the requirement, but the document is still incomplete and editable.

### `need_more_info`

The requirement is in the clarification phase. The user can continue chatting, confirm the requirement, or use optional suggestion flows.

### `confirm_requirement`

The requirement content has been sufficiently stabilized and the user has confirmed the requirement layer.

### `draft_test`

The workflow has moved into test design and test case enrichment.

### `confirm_test`

The test layer is finalized and ready for archival.

### `suggested`

A sidecar display state used for the optional final-candidate suggestion flow. It does not replace the main workflow state.

## Lifecycle States

### `open`

The session is active and visible in the main workspace.

### `closed`

Logical delete. The session is removed from the default active workspace but remains recoverable.

### `archived`

The session is preserved for later review and shown in the archived list by default.

### `deleted`

The session is marked for permanent removal. This state is optional for the demo phase and does not need to be exposed in the UI yet.

## Action Semantics

### Workflow Actions

- `confirm-requirement`
  - Move from `draft_requirement` or `need_more_info` to `confirm_requirement`.
- `reopen-requirement`
  - Move back to `draft_requirement`.
- `confirm-test`
  - Move from `draft_test` to `confirm_test`.
- `reopen-test`
  - Move back to `draft_test`.
- `suggest-final`
  - Generate a candidate final document for display only.
- `apply-suggestion`
  - Merge the suggested candidate into the current session document.

### Lifecycle Actions

- `close`
  - Set lifecycle state to `closed`.
  - Keep the persisted session file.
  - Hide the session from the default active workspace.
- `archive`
  - Set lifecycle state to `archived`.
  - Keep the persisted session file.
  - Show the session in the archived list.
- `delete`
  - Set lifecycle state to `deleted`.
  - Optional for the demo phase.
  - Can be used later for delayed physical cleanup.

## Visibility Rules

### Active Workspace

Show sessions in:

- `open`
- `draft_requirement`
- `need_more_info`
- `confirm_requirement`
- `draft_test`
- `confirm_test`

Hide sessions in:

- `closed`
- `archived`
- `deleted`

### Archived List

Show sessions in:

- `archived`

### Closed List

Show sessions in:

- `closed`

### Deleted List

Not required for the demo UI.

## Persistence Rules

The session store should be backed by per-session JSON files so backend restarts do not lose state.

Recommended storage layout:

```text
data/sessions/
  sess_00ab7f61038e.json
  sess_1f2c3d4e5f6a.json
```

Each persisted session should include:

- `session_id`
- `workflow_state`
- `lifecycle_state`
- `visible`
- `document`
- `extraction`
- `pending_items`
- `conversation_history`
- `similar_cases`
- `round`
- `last_user_input`
- `suggestion_cache`
- `created_at`
- `updated_at`
- `closed_at`
- `archived_at`
- `deleted_at`

### `close`

- Logical delete only.
- Keep the JSON file.
- Mark the session as `closed`.
- Hide it from the default workspace.

### `archive`

- Keep the JSON file.
- Mark the session as `archived`.
- Keep it available for review and recovery.

### `delete`

- Mark the session as `deleted`.
- Physical cleanup can be deferred to a background cleanup job.

## Recommended State Transitions

- `start` -> `draft_requirement`
- `draft_requirement` -> `need_more_info`
- `need_more_info` -> `confirm_requirement`
- `confirm_requirement` -> `draft_test`
- `draft_test` -> `confirm_test`
- `confirm_test` -> `archived`
- any active lifecycle state -> `closed`
- `closed` -> `open`
- `archived` -> `open`
- `closed` -> `deleted`
- `archived` -> `deleted`

## Design Principles

- `close` means logical delete, not hard delete.
- `archive` means preserved and organized, not finished forever.
- Suggestion flows must not alter the main workflow state unless the user explicitly applies them.
- Workflow state and lifecycle state must stay separate.
- Persistence should be simple first: JSON files now, SQLite later if needed.

## Implementation Notes

- Keep the current API paths intact.
- Add persistence behind the existing session store.
- Restore sessions on startup.
- Save sessions after every state-changing action.
- Use `archive` and `close` to control visibility, not to destroy data immediately.


# `/messages` Session State Design

## Goal

`/messages` must behave as a session-level document maintainer, not a stateless re-extractor.
Each user turn should be merged into the current session document so later turns can build on earlier input without losing previously captured facts.

## Problem Statement

The current `/messages` flow behaves like a fresh extraction on each turn.
That causes the model to forget earlier information when the user adds details incrementally.

Example:

- Turn 1: user provides the activity name
- Turn 2: user provides daily reward details
- Result today: turn 2 can overwrite or ignore the activity name if the prior state is not re-injected

This is a state propagation problem, not just a schema problem.

## Design Principles

- Treat `current_document` as the canonical session state.
- Treat `pending_items` as a projection of what is still missing or uncertain.
- Preserve prior facts unless the new turn explicitly revises them.
- Use LLM output for incremental interpretation, not whole-document reset.
- Keep compatibility layers only where they support state continuity.

## Proposed Data Flow

1. The user sends a new `/messages` turn.
2. The backend loads the current session state:
   - `current_document`
   - `pending_items`
   - `conversation_history`
   - `extraction` metadata, if present
3. The LLM interprets the new turn as an incremental update.
4. The backend merges the incremental update into `current_document`.
5. The backend recomputes `pending_items` from the updated document.
6. The updated state is returned to the frontend.

## State Model

### `current_document`

`current_document` is the accumulated draft for the session.
It is the only state that should carry forward previously confirmed or partially confirmed facts.

Responsibilities:

- store accumulated requirement facts
- preserve user-provided details across turns
- accept incremental updates and revisions
- serve as the base for future extraction or planning

### `pending_items`

`pending_items` is the current缺口 projection from `current_document`.
It answers:

- what is still missing
- what is ambiguous
- what is conflicting
- what blocks downstream planning or confirmation

`pending_items` must not become the primary session memory.

### `conversation_history`

`conversation_history` is the turn-by-turn transcript used for prompt context.
It is not the canonical state.

### `extraction`

`extraction` is a process artifact.
It may remain in the API response for compatibility and debugging, but it should not become the source of truth for session accumulation.

## Merge Rules

The merge step should behave deterministically.

- New information:
  - write into `current_document`
- Revised information:
  - replace the previous value, but keep traceability in notes or history
- Conflicting information:
  - preserve the conflict signal
  - mark the corresponding pending item with `quality=conflicting`
- Ambiguous information:
  - preserve the value if useful
  - mark the corresponding pending item with `quality=ambiguous`
- Still missing information:
  - keep it in `pending_items`

The merge step should not clear previously captured facts unless the new turn explicitly supersedes them.

## LLM Responsibilities

The LLM should interpret the new user turn as a delta against the existing document.
It should not re-derive the entire document from scratch on every turn.

The LLM may be used to:

- identify which fields are newly supplied
- identify which fields are revised
- identify conflicts or ambiguities
- suggest the next missing fields

The LLM should not be responsible for:

- erasing prior session state
- generating a brand-new full document from only the latest message
- replacing `current_document` wholesale unless the user explicitly restarts the session

## API Implications

`/messages` should always load and pass the session state back into the LLM prompt.

At minimum, each turn must include:

- current accumulated document
- current pending items
- recent conversation history

If a session is continuing, the backend must not treat the new turn as an isolated extraction.

## Compatibility Guidance

Legacy question-plan shapes should not carry core state.
They should not be the only place where pending information is stored.

## Error Handling

- If the session state is missing, initialize a draft document and continue.
- If the incremental update is invalid, reject the turn or mark it invalid.
- If the LLM returns a partial delta, merge what can be merged and keep unresolved items in `pending_items`.
- If a merge would overwrite a stable fact with a weaker or contradictory value, preserve the conflict in `pending_items`.

## Testing Strategy

The test suite should cover:

- turn 1 writes facts into `current_document`
- turn 2 preserves turn 1 facts while adding new facts
- turn 2 can revise a field without clearing unrelated fields
- `pending_items` is recomputed from the merged document
- ambiguous and conflicting values survive as explicit pending items
- `/messages` does not behave like a stateless re-extraction

## Out of Scope

- Device-level UI automation
- Atomic device actions
- Full multi-agent conversation orchestration redesign
- Frontend rendering changes

## Expected Outcome

After this change, `/messages` should support multi-turn incremental filling:

- the user can provide facts across multiple messages
- the system retains earlier facts
- the system only asks for what is still missing
- downstream planners can trust `current_document` as the session state

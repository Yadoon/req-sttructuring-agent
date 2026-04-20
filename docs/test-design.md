# Test Design for Structured Requirement Agent

## Goal

Keep the structured workflow testable by contract first: pending items, incremental merges, tool use traces, and stage transitions should be stable before any UI or prompt phrasing is considered.

## Testing Principles

- Test contracts before flows, and flows before experience.
- Do not treat natural-language output as the primary target.
- Preserve trace fields on every LLM path.
- Prefer automated checks over manual inspection.

## Priority Levels

### P0: Protocol and Normalization

- `ExtractionResult` must accept string pending items and coerce them into full objects.
- `PendingItem` aliases must normalize to the canonical shape.
- `pending_items` must remain the canonical unresolved-item shape.
- Legacy field aliases must not become the primary output structure.

### P1: Agent and Tool Use

- `ExtractorAgent` must prefer tool use.
- Tool specs must come from the current schema models.
- Unsupported structured output must fall back cleanly.
- Every parse failure must retain `raw_response` and `parse_error`.
- Every tool path must retain `tool_name` and `tool_parameters`.

### P2: Conversation State

- `StructuredConversation` must preserve state across rounds.
- `pending_items` must drive follow-up messaging.
- `round` must increment on every user turn.
- `archive_state` must lock the session after confirmation.

### P3: API Contract and Traceability

- `/analyze_structured` must return `status`, `skill_name`, `document`, and `extraction`.
- `/sessions` must return `session_id`, `status`, `round`, `message`, `document`, `extraction`, and `pending_items`.
- Response models must stay compatible with front-end rendering.

## Recommended Test Matrix

| Layer | What to test | Assertion style |
|---|---|---|
| Protocol | Pydantic schema and coercion | exact field values |
| Normalization | aliases and bad input shapes | canonical output shape |
| LLM client | tool use, fallback, parse trace | kwargs captured on fake client |
| Engine | structured extraction and merge behavior | returned model types and missing items |
| Conversation | state transitions and round tracking | state enum and counters |
| API | response envelopes | response_model-compatible fields |

## Trace Requirements

Every failed LLM path should be inspectable through:

- `raw_response`
- `parse_error`
- `pending_items`
- `tool_name`
- `tool_parameters`

## Development Rule

When adding a new feature:

1. Add or update the smallest failing test first.
2. Verify it fails.
3. Implement the minimal change.
4. Verify the full relevant test slice passes.
5. Keep trace fields intact.

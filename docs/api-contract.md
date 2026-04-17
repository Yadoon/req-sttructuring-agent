# API Contract

## Missing Fields

`missing_fields` is the API-level list of unresolved requirement items returned by `/analyze`.

Each item uses the following normalized shape:

```json
{
  "path": "purchase.price",
  "reason": "请确认是否需要付费购买",
  "priority": "high"
}
```

Field meanings:

- `path`: the canonical missing field path
- `reason`: why this field is missing, or the suggested follow-up question
- `priority`: one of `high`, `medium`, or `low`

Notes:

- The API does not expose legacy variants like `name`, `ask`, `pitfall`, `field`, or `suggested_question` as the primary shape.
- Frontend code should render `path / reason / priority` directly.
- Internal structuring code still uses `MissingField`; the API wrapper exposes `MissingFieldResponse`.

## Sessions

`/sessions` returns a conversation payload for the structured workflow.

Important fields:

- `pending_items`: the current set of unresolved or unconfirmed items for the session
- `history`: the conversation history
- `similar_cases`: retrieved reference cases
- `document`: the current unified `RequirementDocument`
- `extraction`: the latest structured extraction result
- `question_plan`: the latest follow-up question plan, if any

The session payload is stage-aware:

- before requirement confirmation, the backend may still hold draft-oriented business blocks
- after confirmation, the backend should expose the normalized final `RequirementDocument`

`pending_items` is a broader session-level concept than `missing_fields`.
It may contain:

- true missing items
- provided but unconfirmed items
- blocked items
- business rules awaiting confirmation

Each `pending_items` entry can also carry:

- `source`: where this item came from, such as `extraction` or `question_plan`
- `blocking_by`: a list of other field paths that are preventing confirmation

These fields are for coordination and UI display, not for replacing the normalized pending-item identity.

## Draft versus final document

The system intentionally keeps two internal schema layers:

- `RequirementDraft`
  - used during extraction and human confirmation
  - may carry business-block shapes such as `activity`, `checkin`, `time`, `eligibility`, `participation`, `exception_rules`, `data_requirements`, `DerivedLogic`, `SourceFacts`, and `TestCases`
- `RequirementDocument`
  - used after confirmation and for archival output
  - must follow the strict normalized final contract

The draft layer is internal and stage-bound.
The final document is the archive-ready contract returned after confirmation.

## Confirmation APIs

The session workflow supports explicit human confirmation and reopen actions:

- `POST /sessions/{id}/confirm-requirement`
- `POST /sessions/{id}/reopen-requirement`
- `POST /sessions/{id}/confirm-test`
- `POST /sessions/{id}/reopen-test`
- `POST /sessions/{id}/archive`

These endpoints are human-driven state transitions.

Notes:

- confirmation is not automatic
- reopen allows users to continue editing after a confirmation
- the final archive endpoint locks the session result

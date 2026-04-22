# API Response Contract

This repository uses a single response envelope for JSON APIs:

```json
{
  "code": 0,
  "message": "ok",
  "data": {}
}
```

## Contract Rules

- `code = 0` means the request completed successfully.
- `code != 0` means a business or processing error.
- `HTTP 404` is reserved for resource-not-found cases only.
- Other business errors still return `HTTP 200` and are represented by `code`.
- Frontend code must read `code`, `message`, and `data`.

## Standard Error Codes

- `0` - `OK`
- `1001` - `INVALID_ARGUMENT`
- `1002` - `BUSINESS_RULE_VIOLATION`
- `1003` - `LLM_PARSE_ERROR`
- `1004` - `LLM_INCOMPLETE_OUTPUT`
- `1005` - `SUGGESTION_NOT_FOUND`
- `1006` - `SESSION_STATE_CONFLICT`
- `1007` - `DOCUMENT_NOT_CONFIRMABLE`
- `1008` - `RESOURCE_NOT_FOUND`
- `1500` - `INTERNAL_ERROR`

## Backend Layering

- `src/api/models.py`
  - request models
  - response `data` models
  - `ApiResponse`
- `src/api/server.py`
  - routes
  - error-code mapping
  - `_ok()` / `_error()` response helpers
  - exception handlers

## Frontend Layering

- `frontend/api.js`
  - unwraps the envelope
  - throws on `code != 0`
- `frontend/app.js`
  - consumes the unwrapped `data`

## Do Not Reintroduce

- Do not add a middleware that rewrites `response.body_iterator`.
- Do not duplicate the envelope in both middleware and route handlers.
- Do not use top-level legacy response shapes for new endpoints.

## Encoding Policy

- Follow [`docs/agent-conventions.md`](/D:/Workplace/req-structuring-agent/docs/agent-conventions.md) for UTF-8 and text-editing rules.
- Keep generated source files UTF-8 encoded.

## Verification

The contract is covered by:

- `tests/test_api_contract.py`
- `tests/test_session_confirmation_api.py`

## Integration Checklist

Use this list for frontend/backend handoff and smoke testing:

1. Create a session with `POST /sessions`.
   - Send `{"text":"..."}`.
   - Expect `HTTP 200`.
   - Expect `code = 0`.
   - Expect `data.session_id`.

2. Fetch the same session with `GET /sessions/{session_id}`.
   - Expect `HTTP 200`.
   - Expect `code = 0`.
   - Expect `data.latest_suggestion_id` if a suggestion was generated.

3. Generate a final suggestion with `POST /sessions/{session_id}/suggest-final`.
   - Send the standard suggestion request body.
   - Expect `HTTP 200`.
   - Expect `code = 0`.
   - Expect `data.suggestion_id`, `data.suggested_document`, `data.diff_summary`, and `data.remaining_gaps`.

4. Apply the suggestion with `POST /sessions/{session_id}/apply-suggestion`.
   - Send `{"suggestion_id":"..."}` or `{"suggested_document":{...}}`.
   - Expect `HTTP 200`.
   - Expect `code = 0`.
   - Expect `data.document`.

5. Confirm resource-not-found behavior.
   - Use a missing `session_id`.
   - Expect `HTTP 404`.
   - Keep the existing `{"detail": "..."}` body shape.

6. Confirm business-error behavior.
   - Omit required fields or use an invalid `suggestion_id`.
   - Expect `HTTP 200`.
   - Expect `code != 0`.
   - Use `message` for the human-readable error.
   - Use `data` for error details when available.

## Suggestion Diff Shape

`POST /sessions/{session_id}/suggest-final` returns `diff_summary` as a list of display-ready change objects.

Each item uses this shape:

```json
{
  "path": "test_cases[0].title",
  "change_type": "updated",
  "current": "签到成功",
  "suggested": "签到成功后领奖",
  "label": "updated"
}
```

Rules:

- `path` identifies the field or list item being compared.
- `change_type` is one of `added`, `updated`, or `removed`.
- `current` is the current value from the session document.
- `suggested` is the model-generated candidate value.
- `label` is the UI-facing tag and currently mirrors `change_type`.

## Minimal Frontend Checklist

- `frontend/api.js` must unwrap `code/message/data`.
- `frontend/app.js` must consume the unwrapped `data`.
- `requestJson()` must throw when `code != 0`.
- Session reload must preserve `latest_suggestion_id`.
- No frontend code should depend on the old top-level response shape.

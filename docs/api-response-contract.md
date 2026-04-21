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

## Verification

The contract is covered by:

- `tests/test_api_contract.py`
- `tests/test_session_confirmation_api.py`

# session-agent-api Specification

## Purpose
Define a session-based HTTP API for the requirement structuring agent so a single requirement can be refined through multiple rounds of dialogue instead of a single-shot request.

## Scope
- Keep the existing structured extraction core unchanged.
- Add session lifecycle endpoints for multi-turn interaction.
- Preserve the current `/analyze_structured` debugging endpoint.
- Keep the design usable on a single workstation without external infrastructure.

## Design Goals
- Make the user experience feel like an agent with memory.
- Avoid requiring the client to resend the full conversation on every turn.
- Keep the API simple enough to run locally.
- Make state recovery possible without forcing a distributed system.

## Out of Scope
- Multi-user tenancy
- Distributed session storage
- Authentication and authorization
- Frontend implementation details
- Workflow orchestration beyond requirement refinement

## Proposed API

### `POST /sessions`
Create a new conversation session and process the first user input.

#### Request
```json
{
  "text": "每月签到礼包...",
  "skill_name": null
}
```

#### Response
```json
{
  "session_id": "sess_abc123",
  "status": "need_more_info",
  "skill_name": "gift_pack",
  "message": "当前还需要补充以下信息：...",
  "question_plan": {},
  "document": {},
  "extraction": {}
}
```

### `POST /sessions/{session_id}/messages`
Send the next user message for an existing session.

#### Request
```json
{
  "text": "活动从每月1号开始，连续签到7天"
}
```

#### Response
```json
{
  "session_id": "sess_abc123",
  "status": "need_more_info",
  "message": "还需要补充奖励发放规则：...",
  "question_plan": {},
  "document": {},
  "extraction": {}
}
```

### `GET /sessions/{session_id}`
Return the current state of the session.

#### Response
```json
{
  "session_id": "sess_abc123",
  "status": "need_more_info",
  "skill_name": "gift_pack",
  "round": 2,
  "document": {},
  "extraction": {},
  "question_plan": {},
  "history": []
}
```

### `POST /sessions/{session_id}/close`
Close and archive the session.

#### Response
```json
{
  "session_id": "sess_abc123",
  "status": "closed"
}
```

## Session Model
Each session SHALL store:
- `session_id`
- `status`
- `skill_name`
- `round`
- `history`
- `document`
- `extraction`
- `question_plan`
- `similar_cases`

The session model MAY be backed by in-memory storage for the first version. If persistence is added later, the API contract SHOULD remain unchanged.

## State Machine
The session flow SHALL use the following states:
- `need_more_info`
- `complete`
- `no_skill_matched`
- `closed`
- `invalid`

### State transition rules
- A new session SHALL start by processing the first user input.
- If extraction is incomplete, the session SHALL remain in `need_more_info`.
- If the structured document is complete enough, the session SHALL move to `complete`.
- If no matching skill exists, the session SHALL move to `no_skill_matched`.
- If the user closes the session, the session SHALL move to `closed`.

## Data Flow
1. Client creates a session with an initial requirement description.
2. The server runs structured extraction and skill matching.
3. If information is missing, the server returns a question plan.
4. The client sends the next user answer to the same session.
5. The server refines the current extraction state and re-evaluates completion.
6. The final response returns the structured requirement document.

## Storage Strategy
The first implementation SHOULD support a single-workstation deployment.
- Default: in-memory session store
- Optional: local file or SQLite persistence

The design SHOULD avoid requiring Redis, a database cluster, or message broker for the initial version.

## Error Handling
The API SHALL handle these cases explicitly:
- unknown `session_id`
- closed session reuse
- invalid input payload
- no matching skill
- internal extraction failures

Error responses SHOULD include a short human-readable message and keep the session state unchanged unless the session is explicitly invalidated.

## Compatibility
The following endpoints SHALL remain available:
- `POST /analyze`
- `POST /analyze_structured`

These endpoints are for debugging and direct integration use. They SHOULD not be removed until the session API is adopted by callers.

## Testing
The implementation SHOULD include tests for:
- session creation
- first-turn extraction
- multi-turn refinement
- state retrieval
- closing sessions
- no-skill-match behavior
- invalid session handling
- compatibility with the existing structured endpoints

## Acceptance Criteria
- A client can start a session from a single requirement text.
- A client can continue the same requirement through multiple follow-up messages.
- The server keeps the conversation state without requiring the full history to be resent.
- The system still supports the existing structured one-shot API.
- The session flow works on a single workstation without external infrastructure.

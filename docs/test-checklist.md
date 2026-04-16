# Test Checklist for Structured Requirement Agent

## Before You Code

- Add or update a failing test first.
- Decide which layer the change belongs to: protocol, normalization, LLM client, engine, conversation, or API.
- Preserve trace fields in every path that touches LLM output.

## P0: Protocol and Normalization

- `MissingField` must stay `path / reason / priority`.
- `ExtractionResult` must coerce string `missing_fields` into full objects.
- `QuestionPlan` must coerce string `missing_fields` into full objects.
- `MissingFields`, `Missing Fields`, and Chinese aliases must normalize to `missing_fields`.
- `field`, `name`, and `路径` must normalize to `path`.
- `ask`, `suggested_question`, `pitfall`, and `原因` must normalize to `reason`.
- `priority`, `优先级`, and `required` must normalize to `priority`.

## P1: LLM Client and Tool Use

- Claude provider must support tool use through `chat_with_tool`.
- Tool specs must come from `ExtractionResult` and `QuestionPlan` schemas.
- Unsupported structured output must fall back cleanly.
- Every parse failure must retain `raw_response` and `parse_error`.
- Every tool path must retain `tool_name` and `tool_parameters`.

## P2: Engine and Conversation

- `StructuringEngine.process_structured()` must use structured output when available.
- `StructuredConversation` must preserve state across rounds.
- `asked_questions` must prevent repeated follow-up questions.
- `round` must increment on every user turn.
- `archive_state` must lock the session after confirmation.

## P3: API Contract

- `/analyze_structured` must return `status`, `skill_name`, `document`, and `extraction`.
- `/sessions` must return `session_id`, `status`, `round`, `message`, and `question_plan`.
- Response models must stay compatible with front-end rendering.

## What Not to Test

- Do not assert exact natural-language wording from the model.
- Do not use live provider responses in unit tests.
- Do not use manual confirmation as a substitute for automated checks.

## Minimal Test Set for New Features

1. Add a protocol test for the new field shape.
2. Add a normalization test for every alias the feature introduces.
3. Add an LLM client test for the new call shape or fallback.
4. Add an engine or conversation test for the new state transition.
5. Run the smallest relevant pytest slice before merging.

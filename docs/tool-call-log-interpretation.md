# Tool Call Log Interpretation

This document explains how to read the structured logs produced by the requirement workflow.
It is meant to help you determine whether a request actually used tool calling, fell back to JSON mode, or failed before schema validation.

## Key Log Lines

### Planner entry logs

- `Planner call: extractor`
  - The extraction planner was invoked.
  - Useful fields:
    - `skill`
    - `pending_items`
    - `current_document`

- `Planner call: question_plan`
  - Historical log label from the old follow-up question planner.
  - This label is kept only for archived traces and legacy documents.
  - Current session flow uses `pending_items` directly instead of a separate question-plan stage.

- `Planner call: atomic_action_plan`
  - The execution-path planner was invoked.
  - Useful fields:
    - `skill`
    - `test_case_id`
    - `test_case_title`
    - `pending_items`
    - `current_document`

### LLM route logs

- `LLM tool route requested`
  - A tool call was requested from the LLM client.
  - Confirms the code path entered `chat_with_tool`.
  - Useful fields:
    - `model`
    - `provider`
    - `mode`
    - `supports_structured_outputs`
    - `tool`
    - `has_tools_payload`
    - `has_tool_choice`

- `LLM tool route using tool schema`
  - The client built a `tools` payload and a forced `tool_choice`.
  - This means the request attempted real tool calling.
  - Useful fields:
    - `model`
    - `provider`
    - `mode`
    - `tool`
    - `tools_count`
    - `tool_choice`

- `LLM tool call returned`
  - The provider returned a tool call response.
  - This is the strongest signal that tool calling actually happened.
  - Useful fields:
    - `model`
    - `tool`
    - `tool_call_name`
    - `arguments_type`

- `LLM tool route fallback to plain JSON`
  - The client did not use real tool calling.
  - It fell back to plain JSON mode instead.
  - Usually means:
    - the provider or model does not support tool use
    - the current mode is not `tool_use`

- `LLM did not return a tool call`
  - The request used tool mode, but the model did not actually emit a tool call.
  - This is a provider/model behavior issue, not a schema issue.

## How To Interpret the Logs

### Normal tool call path

You should see all of the following in order:

1. `Planner call: ...`
2. `LLM tool route requested`
3. `LLM tool route using tool schema`
4. `LLM tool call returned`

This means the request entered the planner, built the tool schema, and the provider returned a tool call.

### Fallback JSON path

You will see:

1. `Planner call: ...`
2. `LLM tool route requested`
3. `LLM tool route fallback to plain JSON`

This means the request did not use real tool calling. It used the JSON fallback path instead.

### Tool call missing

You will see:

1. `Planner call: ...`
2. `LLM tool route requested`
3. `LLM tool route using tool schema`
4. `LLM did not return a tool call`

This means the request attempted tool calling, but the provider did not actually emit a tool call response.

## Practical Debugging Checklist

- Confirm the planner entry log exists.
- Confirm `LLM tool route requested` exists.
- Confirm `mode=tool_use` if you expected real tool calling.
- Confirm `LLM tool route using tool schema` exists.
- Confirm `LLM tool call returned` exists.
- If `LLM tool route fallback to plain JSON` appears, the request did not use real tool calling.
- If `LLM did not return a tool call` appears, the provider returned a non-tool response even though tool mode was requested.

## Notes

- Schema validation errors after a successful tool call usually mean the model returned a structurally valid but semantically bad payload.
- If you see a Pydantic enum or type error, that usually means the payload reached `model_validate` and failed there.
- If you do not see any planner entry log, the request likely failed before the planner layer.

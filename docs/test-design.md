# Test Design for Structured Requirement Agent

## Goal

让后续开发可以按测试驱动方式推进，优先保证结构化协议、状态机和 tool use 约束稳定，而不是依赖人工逐条验收自然语言输出。

## Testing Principles

- 先测协议，再测流程，最后测体验。
- 不把自然语言措辞当作单测断言目标。
- 所有 LLM 调用都必须保留 trace，便于回放和定位。
- 只允许少量端到端人工验收，不能替代自动测试。

## Priority Levels

### P0: Protocol and Normalization

锁定所有结构化契约，防止字段漂移。

- `MissingField` 只允许 `path / reason / priority`
- `ExtractionResult` 和 `QuestionPlan` 必须能接受字符串缺失字段并自动收敛
- 顶层别名必须归一化到标准字段
- `field / name / suggested_question` 只能作为输入兼容，不得成为输出主结构

### P1: Agent and Tool Use

锁定 Claude tool use 和 JSON fallback 的行为。

- `ExtractorAgent` 必须优先走 tool use
- `QuestionerAgent` 必须只基于 `missing_fields` 生成追问
- tool schema 必须直接来自 Pydantic 模型
- provider 不支持 tool use 时必须回退到现有 JSON 链路

### P2: Conversation State

锁定多轮状态推进和追问去重。

- `START -> NEED_MORE_INFO -> COMPLETE`
- `asked_questions` 必须阻止重复追问
- 归档后会话只能只读
- 同一 `session_id` 的上下文必须保留结构化摘要

### P3: API Contract and Traceability

锁定外部接口和调试线索。

- `/analyze_structured`
- `/sessions`
- `raw_response`
- `parse_error`
- `tool_name`
- `tool_parameters`

## Recommended Test Matrix

| Layer | What to test | Assertion style |
|---|---|---|
| Protocol | Pydantic schema and coercion | exact field values |
| Normalization | aliases and bad input shapes | canonical output shape |
| LLM client | tool use, fallback, parse trace | kwargs captured on fake client |
| Engine | structured extraction and question plan | returned model types and missing fields |
| Conversation | state transitions and round tracking | state enum and counters |
| API | response envelopes | response_model-compatible fields |

## What Not to Test

- Do not assert exact Chinese wording for every prompt-generated sentence.
- Do not rely on live provider responses in unit tests.
- Do not use manual inspection as the primary verification method.

## Trace Requirements

Every failed LLM path should be inspectable through:

- `raw_response`
- `parse_error`
- `missing_fields`
- `question_plan`
- `tool_name`
- `tool_parameters`

## Development Rule

When adding a new feature:

1. Add or update the smallest failing test first.
2. Verify it fails.
3. Implement the minimal change.
4. Verify the full relevant test slice passes.
5. Keep trace fields intact.

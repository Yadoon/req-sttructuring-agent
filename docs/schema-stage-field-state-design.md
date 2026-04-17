# Unified Schema, Pending Items, and Human Confirmation Design

Status: design only. Do not implement until explicitly approved.

## Goal

Keep a single final `RequirementDocument` as the external contract, while adding internal pending-item tracking and human confirmation steps so that:

- model output stays stable
- context is not lost across turns
- user-provided values are not treated as final until confirmed
- requirement confirmation and test confirmation are explicit business actions

## Why keep one unified schema

The system was originally designed around a single final schema to reduce model drift and context loss.

That goal remains valid:

- one final document is easier to validate
- one final document is easier to archive
- one final document preserves the "fill the form" workflow

So this design does not split the public contract into multiple output schemas.

## Two-layer contract

The current workflow needs both a flexible draft layer and a strict final layer.

This is not a public-contract split. It is an internal stage contract:

- `RequirementDraft`
  - used during extraction and human confirmation
  - accepts business-oriented draft blocks
  - prioritizes information capture over strict final shape
- `RequirementDocument`
  - used after requirement and test confirmation
  - remains the single strict final document
  - only contains normalized archive-ready content

The draft layer exists because the model naturally produces business blocks such as:

- `activity`
- `checkin`
- `time`
- `eligibility`
- `participation`
- `exception_rules`
- `data_requirements`
- `DerivedLogic`
- `SourceFacts`
- `TestCases`

These shapes are useful during extraction, but they are not yet final-document compliant.

## External contract

The final output remains a single `RequirementDocument`.

Its top-level shape stays:

- `schema_version`
- `metadata`
- `source_facts`
- `derived_logic`
- `test_cases`
- `coverage`
- `audit`

The final document is the archive shape, not the extraction shape.

## Draft-to-final mapping

The internal draft layer should be normalized into the final document only after human confirmation.

Recommended mapping:

- `activity`, `time`, `eligibility`, `participation`, `exception_rules`, `data_requirements`
  - become draft facts and rules
- `SourceFacts`
  - become `source_facts`
- `DerivedLogic`
  - become `derived_logic`
- `TestCases`
  - become `test_cases`

Draft fields that do not yet fit the final contract should remain in the draft layer until they are either:

- confirmed and normalized
- or converted into `pending_items` for follow-up

## Single context, staged validation

The system should preserve one continuous requirement context through the whole workflow.

This means:

- one evolving requirement object is kept alive across turns
- the model keeps filling the same context instead of shuttling data between unrelated schemas
- stage changes affect validation rules, not the underlying conversation context

Stage boundaries should tighten or relax validation, but they should not fragment the context into separate documents.

## Internal pending items

The old term `missing_fields` is too narrow for the real workflow and should be treated as a legacy compatibility term.

The system should use a broader internal concept:

- `pending_items`

Each pending item can represent:

- a true missing field
- a provided but unconfirmed field
- a blocked dependency
- a business rule that still needs human confirmation

Each item can carry an internal state:

- `missing`
  - no usable value exists yet
- `provided`
  - user has provided a value, but it has not passed validation yet
- `validated`
  - value is confirmed and can be used downstream
- `blocked`
  - the item cannot be finalized yet because of unresolved dependencies or rules

Each pending item can also carry coordination metadata:

- `source`
  - where the item originated, such as `extraction` or `question_plan`
- `blocking_by`
  - a list of other field paths or rules that are preventing confirmation

This makes `pending_items` a "pending confirmation set" rather than just an empty-field list.

Legacy note:

- `missing_fields` remains useful for backward-compatible APIs such as `/analyze`
- new collaborative session flows should use `pending_items` as the primary concept

## Human confirmation workflow

The workflow is driven by explicit human actions, not by model self-advancement.

Recommended collaboration stages:

- `draft_requirement`
  - extract raw facts and requirement rules into a draft
- `confirm_requirement`
  - planner or business owner reviews, corrects, and confirms the requirement draft
- `draft_test`
  - generate test cases from the confirmed requirement
- `confirm_test`
  - QA reviews, corrects, and confirms the test draft
- `archive`
  - finalize the overall session and lock the result

These are collaboration stages, not model-only stages.

Draft and final schemas are aligned to these collaboration stages, but the same requirement context remains continuous:

- `draft_requirement`
  - accepts `RequirementDraft`
- `confirm_requirement`
  - normalizes the draft into `RequirementDocument`
- `draft_test`
  - may extend the draft while keeping confirmed requirement data stable
- `confirm_test`
  - normalizes test content into the final document
- `archive`
  - locks the final `RequirementDocument`

The stage boundary changes:

- which items must be present
- which items may stay pending
- which items require human confirmation
- which validation rules are enforced

The stage boundary should not create separate parallel contexts.

### Stage constraints

- `draft_requirement` should not rewrite already confirmed test artifacts
- `confirm_requirement` should freeze requirement-side content once approved
- `draft_test` should only build on confirmed requirement content
- `confirm_test` should freeze test-side content once approved
- `archive` should only confirm and lock the final deliverable

## Confirmation APIs

Human confirmation should be explicit through API calls.

Recommended minimal endpoints:

- `POST /sessions/{id}/confirm-requirement`
- `POST /sessions/{id}/confirm-test`
- `POST /sessions/{id}/reopen-requirement`
- `POST /sessions/{id}/reopen-test`
- `POST /sessions/{id}/archive`

Optional finer-grained endpoints, if needed later:

- `POST /sessions/{id}/approve`
- `POST /sessions/{id}/reject`
- `POST /sessions/{id}/request-changes`

Design rule:

- confirmation is always a human click
- state changes only after confirmation
- users can reopen a stage and edit again
- re-confirmation re-locks the stage

## Validation layers

Validation is split into three layers.

### 1. Schema validation

Handled by Pydantic.

Purpose:

- type safety
- required fields
- enum validation
- extra field rejection

### 2. Business validation

Handled by custom rules.

Purpose:

- detect conflicting business logic
- detect missing dependencies
- detect invalid combinations

Examples:

- new-user reward must clarify whether it stacks with day-1 reward
- retry policy must clarify what happens after a second failure
- timezone must be explicit for date boundaries

### 3. Stage validation

Handled by the coordinator.

Purpose:

- decide whether a pending item can move from `provided` to `validated`
- decide whether the session can move to the next collaboration stage
- decide whether a stage can be confirmed, reopened, or archived

## Agent responsibilities

### Extractor

- collect raw facts
- identify pending items
- emit a requirement draft while keeping the shared context continuous

### Validator

- check whether provided values are acceptable
- detect conflicts and unresolved dependencies
- determine whether a pending item can move to `validated`

### Questioner

- ask only for items that are still `missing`, `provided`, or `blocked`
- prioritize blocking items first
- support either requirement confirmation or test confirmation depending on stage

### Synthesizer

- use confirmed requirement content to produce `test_cases`

## Design principles

- Keep one external document.
- Keep one continuous requirement context.
- Keep pending items internally.
- Keep human confirmation explicit.
- Keep stage-based validation instead of multi-document handoff.
- Treat validation and confirmation as more important than mere user response.

## Non-goals

- Do not split the public contract into multiple output documents.
- Do not make skill matching a hard routing gate.
- Do not treat user-provided values as final until validation passes.
- Do not let model output bypass human confirmation stages.

## Current implementation gaps

This section records the current gap between the design and the existing codebase.

1. Stage model is not yet aligned.
   - Design uses:
     - `draft_requirement`
     - `confirm_requirement`
     - `draft_test`
     - `confirm_test`
     - `archive`
   - Current code still uses conversation states like:
     - `start`
     - `extracting`
     - `need_more_info`
     - `complete`
     - `invalid`

2. Pending-item tracking is not yet explicit.
   - Design uses:
     - `pending_items`
     - internal states:
       - `missing`
       - `provided`
       - `validated`
       - `blocked`
   - Current code still primarily tracks:
     - `missing_fields`
     - `raw_fields`
     - `question_plan`

3. Validation layers are still partially implicit.
   - Schema validation exists.
   - Business validation and stage validation are not yet expressed as clear, separate components.

4. Agent responsibilities are not fully split.
   - Current code has:
     - `ExtractorAgent`
     - `QuestionerAgent`
     - `StructuringEngine`
     - `ConversationCoordinator`
   - The design still expects a clearer `Validator` role and a more explicit `Synthesizer` boundary.

5. Human confirmation nodes are not first-class yet.
   - Requirement confirmation and test confirmation are part of the business workflow.
   - The current code does not yet expose them as explicit state transitions or dedicated interfaces.

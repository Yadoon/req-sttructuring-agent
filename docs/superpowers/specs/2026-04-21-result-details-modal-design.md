# Result Details Modal Design

## Goal

Move detailed result exploration out of the main page and into a dedicated modal.

The main page should stay focused on conversation and short status summaries.
Detailed structured output should be visible through an explicit `查看详情` entry point.

This modal must work for both:

- normal question-and-answer results
- smart completion candidates

## Problem Statement

The current structured result can include:

- completion status
- pending items
- source facts
- derived logic
- test cases
- atomic action plans

Rendering all of that inline makes the main page noisy and harder to scan.

Users first want to know:

- is this complete?
- if not, what still needs human intervention?
- what evidence, logic, and tests were produced?

The detailed content should be available, but not always visible.

## UX Principle

The result area should use progressive disclosure:

1. show a compact summary on the main page
2. provide a single `查看详情` button
3. open a modal for detailed inspection

Do not expand the main page into a large structured document viewer.

## Main Page Contract

The current result card should only show:

- current status
- completion level
- pending count
- conflict count
- candidate confidence when available
- `查看详情` button

The main page is not responsible for full structured browsing.
It is only the entry point and summary surface.

## Modal Contract

The modal is the dedicated detail viewer.

It must display the same result structure for all result types:

- regular structured extraction
- refine output
- smart completion candidate

The modal must be able to show:

- completion summary
- pending / human intervention items
- source facts
- derived logic
- test cases
- atomic action plans

## Modal Layout

### 1. Title Bar

Show:

- session title or skill name
- current stage
- close button

If the result is a smart completion candidate, show a small label such as:

- `候选 final`

### 2. Summary Strip

Show compact status blocks:

- completion percentage
- confirmability
- pending count
- conflict count
- confidence

This section should be short and always visible at the top of the modal.

### 3. Human Intervention Panel

This is the highest-priority content area after the summary.

Display only non-clear pending items.

Sort order:

- conflicting
- underspecified
- ambiguous

Each item should show:

- path
- quality
- priority
- reason
- blocking_by when available

This panel is meant to answer:

- what still needs a human
- what is blocking completion

### 4. Collapsible Detail Panels

The modal should contain three collapsible detail panels:

- facts and logic
- test cases
- atomic action plans

Each panel should have:

- title
- item count
- expand / collapse control

Each panel is collapsed by default.

## Detail Panel Rules

### Facts and Logic

This panel groups:

- `source_facts`
- `derived_logic`

Default summary fields:

- id
- name or text
- type
- confidence

Expanded fields:

- evidence
- rules
- state_changes
- exceptions

### Test Cases

This panel shows:

- `test_cases`

Default summary fields:

- case_id
- title
- priority
- type
- linked_logic_ids
- preconditions count
- steps count

Expanded fields:

- preconditions
- test_data
- steps
- assertions
- postconditions
- tags

### Atomic Action Plans

This panel shows:

- `atomic_action_plans`

Default summary fields:

- plan_id
- title
- case_id
- start_state
- entry_point

Expanded fields:

- preconditions
- route_steps
- branch_rules
- fallback_steps
- expected_outcomes

This panel should be visually quieter than test cases.

## Navigation Inside the Modal

If the modal becomes long, add a lightweight in-modal jump bar:

- summary
- intervention
- facts
- tests
- plans

This should scroll to sections, not switch views.

Do not use tabs for the main structure.
Tabs would hide content that users often compare side-by-side.

## Interaction Rules

- Clicking `查看详情` opens the modal
- Closing the modal returns to the main conversation page
- Clicking a pending item can highlight related detail items later
- The modal must not interrupt the conversation flow

## Scope of Use

The same modal must be used for:

- normal structured question-answer results
- smart completion results

The data source changes.
The UI structure does not.

## Mobile Behavior

On mobile, the modal should become a full-screen sheet or full-height dialog.

Recommended ordering stays the same:

- summary
- intervention
- facts
- tests
- plans

Default collapsed behavior becomes more important on mobile.

## Data Dependencies

The modal depends on the existing structured result payload, including:

- `current_document`
- `suggested_document`
- `pending_items`
- `diff_summary`
- `remaining_gaps`
- `source_facts`
- `derived_logic`
- `test_cases`
- `atomic_action_plans`

It does not require a separate backend endpoint.
It only needs the current session result payload.

## Implementation Boundaries

### Frontend

Add or extend:

- current result summary card
- `查看详情` button
- modal container
- modal renderer
- collapsible panels

### Backend

No new backend route is required for the modal itself.
It reuses existing session and result payloads.

## Testing

The frontend should be tested for:

- summary card renders with minimal main-page content
- modal opens from `查看详情`
- modal renders summary, pending items, facts, tests, and plans
- collapse / expand behavior works
- smart completion and normal result payloads render identically in structure

## Non-Goals

This design does not:

- redesign the conversation flow
- change session lifecycle
- add new result data models
- change smart completion behavior

It only changes how detailed results are displayed.

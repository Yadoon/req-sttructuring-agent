# Context and Stage Validation Note

Status: explanation only. This document records the current design intent and should not be treated as a separate implementation contract.

## Why this note exists

The workflow uses one continuous requirement context across extraction, confirmation, and archive. We do not want to split the same requirement into unrelated draft schemas and move data between them repeatedly.

The model should keep filling the same evolving context. The stage only changes what the system accepts, what it asks for, and what it allows to be confirmed.

## Context boundaries

- Keep one continuous requirement context across the workflow.
- Do not split the same requirement into unrelated draft schemas and shuttle data between them.
- Stage changes should only adjust validation rules, pending-item handling, and confirmation gates.
- Keep one evolving result object through the workflow, then tighten validation as the session progresses.
- The final archive still resolves to the strict `RequirementDocument`.

## Core rule

- one requirement context
- one evolving result object
- stage-specific validation rules
- explicit human confirmation

## What changes by stage

The stage changes:

- which items are required
- which items may stay pending
- which items need human confirmation
- which validation rules must pass before confirmation or archive

The stage does not change:

- the underlying requirement context
- the single end goal of producing an archive-ready requirement document

## Draft versus final

The system may accept draft-shaped content early in the workflow, but that content still belongs to the same context.

Later stages tighten the validation rules until the final `RequirementDocument` can be archived.

This means:

- early turns can be flexible
- later turns are stricter
- the same context continues the whole time

## Why this is better for this project

- It preserves context continuity.
- It reduces information shuttling between multiple schemas.
- It keeps the workflow closer to the way humans actually confirm requirements.
- It still allows strict archive-time validation.

## Non-goals

- Do not split the same requirement into multiple unrelated conversation contexts.
- Do not treat each stage as a separate document pipeline.
- Do not let stage transitions replace the shared context.

## Development contract

- Keep a single continuous context and do not move the same requirement between unrelated schemas.
- Stage changes only tighten or relax validation, pending-item handling, and confirmation rules.
- Early turns may stay draft-like, but the workflow should still converge to a strict `RequirementDocument`.
- `skill` only provides auxiliary hints and stage-specific prompts; it must not decide the workflow path.
- `missing_fields` remains for legacy APIs only; `pending_items` is the primary concept for the session workflow.
- Human confirmation, reopen, and archive actions must stay explicit API-driven operations.

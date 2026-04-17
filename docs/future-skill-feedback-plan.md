# Future Skill Feedback Plan

Status: exploratory only. Do not implement yet.

## Safety boundary

- Structured extraction must continue even when no skill matches.
- `skill` is an auxiliary hint for traceability, retrieval, and future ranking, not a hard routing gate.
- Do not use skill matching to terminate a session or block extraction.
- Keep schema validation strict in Pydantic / tool schema / normalization layers, not in skill routing.

## Goal

Use user feedback and confirmed session outcomes to improve skill recommendation quality over time.

## Why this is not in scope now

- Current structured extraction must remain independent from skill matching.
- Skill should stay as auxiliary context and trace data, not a hard routing gate.
- The current priority is stable extraction, question planning, and API/front-end contract consistency.

## Future exploration ideas

### 1. Skill metadata in vector storage

Store skill-related metadata alongside indexed documents or chunks:

- `skill_name`
- `skill_version`
- `feedback_label`
- `accepted_by_user`
- `rejected_by_user`
- `session_id`
- `created_at`

This would allow later filtering and analysis without changing the main extraction flow.

### 2. Feedback loop for skill recommendation

Record when:

- the system suggests a skill
- the user accepts it
- the user overrides it
- a session is archived successfully

These signals can later be used to improve matching, ranking, or retriever filtering.

### 3. Skill ranking instead of hard matching

Future skill selection could become:

- generic extraction first
- optional skill suggestion second
- skill used as a ranked hint, not a decision gate

That would preserve schema strictness while reducing false matches such as `签到` vs `礼包`.

## Notes

- This document is intentionally non-binding.
- No code changes should be made for this plan until it is explicitly approved.

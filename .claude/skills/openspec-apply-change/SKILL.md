---
name: openspec-apply-change
description: Implement tasks from an OpenSpec change.
license: MIT
compatibility: Requires openspec CLI.
metadata:
  author: openspec
  version: "1.0"
---

Implement tasks from an OpenSpec change.

**Input**: Optionally specify a change name. If omitted, infer from context or prompt.

**Steps**

1. **Select the change**
2. **Check status** via `openspec status --change "<name>" --json`
3. **Get apply instructions** via `openspec instructions apply --change "<name>" --json`
4. **Read context files** from `contextFiles` output
5. **Implement tasks** - loop through pending tasks, make changes, mark complete
6. **Show status** on completion or pause

**Guardrails**
- Keep going through tasks until done or blocked
- Always read context files before starting
- Keep code changes minimal and scoped to each task
- Update task checkbox immediately after completing each task
- Pause on errors, blockers, or unclear requirements

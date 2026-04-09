---
name: openspec-archive-change
description: Archive a completed change in the experimental workflow.
license: MIT
compatibility: Requires openspec CLI.
metadata:
  author: openspec
  version: "1.0"
---

Archive a completed change in the experimental workflow.

**Input**: Optionally specify a change name. If omitted, prompt for selection.

**Steps**

1. **Prompt for change selection** if not provided
2. **Check artifact completion status**
3. **Check task completion status**
4. **Assess delta spec sync state**
5. **Perform the archive** - move to `openspec/changes/archive/YYYY-MM-DD-<name>`
6. **Display summary**

**Guardrails**
- Always prompt for change selection if not provided
- Don't block archive on warnings - just inform and confirm
- Preserve .openspec.yaml when moving to archive

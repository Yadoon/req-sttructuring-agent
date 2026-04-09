---
name: openspec-propose
description: Propose a new change with all artifacts generated in one step.
license: MIT
compatibility: Requires openspec CLI.
metadata:
  author: openspec
  version: "1.0"
---

Propose a new change - create the change and generate all artifacts in one step.

I'll create a change with artifacts:
- proposal.md (what & why)
- design.md (how)
- tasks.md (implementation steps)

When ready to implement, run /opsx:apply

---

**Input**: The user's request should include a change name (kebab-case) OR a description of what they want to build.

**Steps**

1. **If no clear input provided, ask what they want to build**
2. **Create the change directory** via `openspec new change "<name>"`
3. **Get the artifact build order** via `openspec status --change "<name>" --json`
4. **Create artifacts in sequence until apply-ready**
5. **Show final status**

**Guardrails**
- Create ALL artifacts needed for implementation
- Always read dependency artifacts before creating a new one
- If context is critically unclear, ask the user
- If a change with that name already exists, ask if user wants to continue it or create a new one

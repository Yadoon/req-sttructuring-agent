# `/messages` Session-State Incremental Update Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert `/messages` into a session-level document maintainer that merges incremental patches into `current_document` and recomputes `pending_items` from the merged state.

**Architecture:** Keep `current_document` as the session source of truth. Make the LLM emit only a delta patch for the latest turn, let the backend merge that patch deterministically, and derive `pending_items` from the merged document. Preserve conflict and ambiguity as explicit pending state instead of overwriting facts silently.

**Tech Stack:** Python, FastAPI, Pydantic, pytest

---

### Task 1: Add an incremental patch contract and merge helpers

**Files:**
- Modify: `src/structuring/protocol.py`
- Modify: `src/structuring/schema.py`
- Test: `tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

```python
from structuring.protocol import RequirementPatch

def test_requirement_patch_accepts_incremental_updates():
    patch = RequirementPatch.model_validate(
        {
            "status": "need_more_info",
            "document_patch": {"activity": {"name": "activity a"}},
            "conflicts": [{"path": "time.end", "current": "today", "incoming": "tomorrow", "reason": "conflict"}],
            "pending_items": [{"path": "time.end", "reason": "Need clarification", "quality": "conflicting"}],
            "confidence": 0.7,
        }
    )

    assert patch.document_patch["activity"]["name"] == "activity a"
    assert patch.conflicts[0]["path"] == "time.end"
    assert patch.pending_items[0].quality.value == "conflicting"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_protocol.py::test_requirement_patch_accepts_incremental_updates -q`
Expected: fail because `RequirementPatch` does not exist yet.

- [ ] **Step 3: Write minimal implementation**

Add a new `RequirementPatch` model with:
- `status`
- `document_patch`
- `pending_items`
- `conflicts`
- `notes`
- `confidence`

Add a small `merge_requirement_draft(base, patch)` helper in `schema.py` that recursively merges dict-shaped draft sections, replaces scalar values only when the patch provides a non-`None` value, and preserves unrelated fields.

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_protocol.py::test_requirement_patch_accepts_incremental_updates -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/structuring/protocol.py src/structuring/schema.py tests/test_protocol.py
git commit -m "feat: add incremental requirement patch contract"
```

### Task 2: Make structured prompts ask for deltas, not full rewrites

**Files:**
- Modify: `src/structuring/prompt.py`
- Test: `tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

```python
from structuring.prompt import build_extraction_prompt
from structuring.protocol import PromptContext, ConversationTurn
from structuring.schema import RequirementDraft

def test_extraction_prompt_requests_incremental_patch():
    context = PromptContext(
        skill_name="gift_pack",
        skill_spec={"skill": "gift_pack", "target_schema": "RequirementDraft"},
        current_document=RequirementDraft(activity={"name": "already known"}),
        pending_items=[],
        conversation_history=[ConversationTurn(role="user", content="add reward details")],
        similar_cases=[],
    )

    messages = build_extraction_prompt(context)

    assert "incremental patch" in messages[0]["content"]
    assert "do not rewrite the whole document" in messages[0]["content"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_protocol.py::test_extraction_prompt_requests_incremental_patch -q`
Expected: fail because the prompt still reads like a full extraction prompt.

- [ ] **Step 3: Write minimal implementation**

Update the extraction system prompt to explicitly require:
- use `current_document` as the starting point
- emit only a delta patch
- keep unchanged fields out of the patch unless needed for context
- surface conflicts instead of overwriting stable values

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_protocol.py::test_extraction_prompt_requests_incremental_patch -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/structuring/prompt.py tests/test_protocol.py
git commit -m "feat: prompt model for incremental document patches"
```

### Task 3: Merge incremental patches into the session document

**Files:**
- Modify: `src/api/coordinator.py`
- Modify: `src/api/conversation_structured.py`
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_second_turn_preserves_first_turn_fields(client):
    session = client.post("/sessions", json={"text": "activity name is monthly gift pack"}).json()
    session_id = session["session_id"]

    client.post(f"/sessions/{session_id}/messages", json={"text": "reward is 10 coins every day"})
    payload = client.get(f"/sessions/{session_id}").json()

    assert payload["document"]["activity"]["name"] == "monthly gift pack"
    assert payload["document"]["participation"] is not None or payload["document"]["time"] is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_second_turn_preserves_first_turn_fields -q`
Expected: fail because the session still behaves like a turn-local extraction flow.

- [ ] **Step 3: Write minimal implementation**

Add a merge method on `ConversationCoordinator` that:
- keeps `context.document` as the persistent base
- merges `RequirementPatch.document_patch` into the existing draft
- records conflict entries separately
- rebuilds `context.pending_items` from the merged document and explicit conflicts

Update `StructuredConversation._handle_refine` to call the merge path after every message and return the merged `document` plus the recomputed `pending_items`.

Update `StructuringEngine.refine_structured` so the structured path receives the previous document, applies the patch, and returns the merged `ExtractionResult` instead of a fresh one.

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_second_turn_preserves_first_turn_fields -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/coordinator.py src/api/conversation_structured.py src/structuring/__init__.py tests/test_session_confirmation_api.py
git commit -m "feat: merge session messages into current document"
```

### Task 4: Recompute pending items from the merged document

**Files:**
- Modify: `src/api/coordinator.py`
- Modify: `src/structuring/schema.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_pending_items_reflect_cumulative_missing_fields(client):
    session = client.post("/sessions", json={"text": "activity name is monthly gift pack"}).json()
    session_id = session["session_id"]

    payload = client.get(f"/sessions/{session_id}").json()
    assert isinstance(payload["pending_items"], list)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_pending_items_reflect_cumulative_missing_fields -q`
Expected: fail until the recomputation path uses merged document state consistently.

- [ ] **Step 3: Write minimal implementation**

Add a deterministic pending-item derivation helper that:
- reads the merged `current_document`
- preserves conflict items with `quality=conflicting`
- preserves ambiguous items with `quality=ambiguous`
- emits only the remaining missing or blocked items

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_pending_items_reflect_cumulative_missing_fields -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/coordinator.py src/structuring/schema.py tests/test_session_confirmation_api.py
git commit -m "feat: derive pending items from merged session state"
```

### Task 5: Verify the end-to-end session flow

**Files:**
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_conflict_is_explicit_and_waits_for_follow_up(client):
    session = client.post("/sessions", json={"text": "activity name is monthly gift pack"}).json()
    session_id = session["session_id"]

    client.post(f"/sessions/{session_id}/messages", json={"text": "activity name is weekly gift pack instead"}).json()
    payload = client.get(f"/sessions/{session_id}").json()

    assert any(item["quality"] == "conflicting" for item in payload["pending_items"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_conflict_is_explicit_and_waits_for_follow_up -q`
Expected: fail until conflict handling is wired all the way through the conversation response.

- [ ] **Step 3: Write minimal implementation**

Ensure the response payload returns:
- merged `document`
- recomputed `pending_items`
- unchanged `conversation_history`
- explicit conflict entries rather than silent overwrite

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_conflict_is_explicit_and_waits_for_follow_up -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/test_session_confirmation_api.py
git commit -m "test: cover explicit conflict handling in sessions"
```

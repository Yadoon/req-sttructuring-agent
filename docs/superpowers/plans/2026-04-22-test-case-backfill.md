# Test Case Backfill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a session-scoped backend endpoint that generates additional test cases from the current session document, merges them into the session, and persists the updated session state.

**Architecture:** Reuse the existing structured session and document merge path instead of introducing a separate storage model. Add one API endpoint that reads the current session, asks the structuring engine to backfill `test_cases` and matching `atomic_action_plans`, merges the result into the live `RequirementDraft`, and persists the session. Keep ID assignment and deduplication inside the merge layer so repeated backfill calls remain stable.

**Tech Stack:** FastAPI, Pydantic, existing `StructuredConversation`, existing `StructuringEngine`, existing session persistence helpers, pytest.

---

### Task 1: Define the backfill request and response contracts

**Files:**
- Modify: `src/api/models.py`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Write the failing test**

```python
from api.models import BackfillTestCasesRequest, BackfillTestCasesData


def test_backfill_request_accepts_generation_controls():
    payload = BackfillTestCasesRequest.model_validate(
        {"count": 3, "strictness": "balanced", "include_logic": True}
    )
    assert payload.count == 3
    assert payload.strictness == "balanced"
    assert payload.include_logic is True


def test_backfill_response_includes_merged_document_and_counts():
    payload = BackfillTestCasesData.model_validate(
        {
            "session_id": "sess_demo",
            "status": "need_more_info",
            "generated_test_cases": 2,
            "merged_test_cases": 5,
            "generated_atomic_action_plans": 2,
            "merged_atomic_action_plans": 4,
            "document_summary": {
                "present": True,
                "schema_version": "draft",
                "test_cases": 5,
                "atomic_action_plans": 4,
            },
            "document": {
                "schema_version": "draft",
                "source_facts": [],
                "derived_logic": [],
                "test_cases": [],
                "atomic_action_plans": [],
            },
        }
    )
    assert payload.session_id == "sess_demo"
    assert payload.generated_test_cases == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: fail because the new request and response models do not exist yet.

- [ ] **Step 3: Write minimal implementation**

```python
class BackfillTestCasesRequest(BaseModel):
    count: int = 3
    strictness: str = "balanced"
    include_logic: bool = True


class BackfillTestCasesData(BaseModel):
    session_id: str
    status: str
    generated_test_cases: int
    merged_test_cases: int
    generated_atomic_action_plans: int
    merged_atomic_action_plans: int
    document_summary: dict
    document: dict | None = None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: PASS.

---

### Task 2: Add the structuring-engine backfill method

**Files:**
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_structuring.py`
- Test: `tests/test_protocol.py`

- [ ] **Step 1: Write the failing test**

```python
def test_backfill_test_cases_merges_new_cases_into_existing_document():
    # Build a session with an existing draft document that already has one test case.
    # Stub the LLM/planner path so the engine returns one new case and one new atomic action plan.
    # Assert the returned document contains both the original and the new case, and that IDs are stable.
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_structuring.py tests/test_protocol.py -q`
Expected: fail because the engine has no backfill method yet.

- [ ] **Step 3: Write minimal implementation**

```python
def backfill_test_cases(
    self,
    *,
    session,
    count: int = 3,
    strictness: str = "balanced",
    include_logic: bool = True,
) -> dict:
    context = getattr(getattr(session, "_coordinator", None), "context", None)
    if context is None or context.document is None:
        raise ValueError("session document is required")

    current_document = context.document.model_dump(exclude_none=True) if hasattr(context.document, "model_dump") else {}
    suggested_document = self.suggest_additional_test_cases(
        session=session,
        count=count,
        strictness=strictness,
        include_logic=include_logic,
    )
    merged_document = merge_requirement_draft(current_document, suggested_document)
    merged_document = self._assign_backfill_ids(merged_document)
    context.document = RequirementDraft.model_validate(merged_document)
    return {
        "status": "backfilled",
        "generated_test_cases": len(suggested_document.get("test_cases") or []),
        "merged_test_cases": len(merged_document.get("test_cases") or []),
        "generated_atomic_action_plans": len(suggested_document.get("atomic_action_plans") or []),
        "merged_atomic_action_plans": len(merged_document.get("atomic_action_plans") or []),
        "document": merged_document,
    }
```

```python
def _assign_backfill_ids(self, document: dict) -> dict:
    # Assign stable TC-xxx and AP-xxx identifiers to any new items that are missing IDs,
    # using the current maximum numeric suffix already present in the document.
    ...
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_structuring.py tests/test_protocol.py -q`
Expected: PASS.

---

### Task 3: Expose the backfill endpoint in the API

**Files:**
- Modify: `src/api/server.py`
- Test: `tests/test_api_contract.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_backfill_endpoint_merges_document_and_persists(client, tmp_path):
    resp = client.post("/sessions/sess_demo/test-cases/backfill", json={"count": 2, "strictness": "balanced", "include_logic": True})
    payload = resp.json()["data"]
    assert payload["session_id"] == "sess_demo"
    assert payload["generated_test_cases"] >= 0
    assert payload["merged_test_cases"] >= payload["generated_test_cases"]
    assert "document" in payload
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: fail because the endpoint does not exist yet.

- [ ] **Step 3: Write minimal implementation**

```python
@app.post("/sessions/{session_id}/test-cases/backfill", response_model=ApiResponse)
def backfill_test_cases(session_id: str, req: BackfillTestCasesRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    result = engine.backfill_test_cases(
        session=convo,
        count=req.count,
        strictness=req.strictness,
        include_logic=req.include_logic,
    )
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **result})
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: PASS.

---

### Task 4: Make the backfill generation path produce merge-safe artifacts

**Files:**
- Modify: `src/structuring/prompt.py`
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_suggestion_two_phase.py`
- Test: `tests/test_suggest_final_atomic_action_plans.py`

- [ ] **Step 1: Write the failing test**

```python
def test_backfill_prompt_requests_case_and_plan_pairs():
    # Assert the prompt used by the backfill path explicitly asks for test_cases plus matching atomic_action_plans.
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py tests/test_suggest_final_atomic_action_plans.py -q`
Expected: fail until the backfill prompt path exists and asks for merge-safe output.

- [ ] **Step 3: Write minimal implementation**

```python
def build_backfill_prompt(...):
    return (
        "Generate additional scenario-based test_cases from the current document.\n"
        "Return merge-safe draft items only.\n"
        "Every executable scenario should also have a matching AtomicActionPlanDraft.\n"
        "Use existing case_id / plan_id when present; leave them blank when the caller will assign them.\n"
        "Do not rewrite unchanged sections of the document."
    )
```

```python
def backfill_test_cases(...):
    # Reuse the same sanitization and normalization path as suggest_final, but scope generation to test_cases and plans.
    ...
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py tests/test_suggest_final_atomic_action_plans.py -q`
Expected: PASS.

---

### Task 5: Add persistence and round-trip coverage for backfilled test cases

**Files:**
- Modify: `tests/test_session_persistence.py`
- Modify: `tests/test_api_contract.py`

- [ ] **Step 1: Write the failing test**

```python
def test_backfilled_test_cases_survive_session_reload(tmp_path):
    # Call the new endpoint, persist the session, reload it through session_to_payload/load_all_sessions,
    # and assert the merged test_cases and atomic_action_plans are still present.
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_persistence.py tests/test_api_contract.py -q`
Expected: fail until the API persists the mutated conversation state.

- [ ] **Step 3: Write minimal implementation**

```python
# No new persistence format is needed.
# Ensure backfill mutates the live conversation document and the API calls _persist_session(session_id, convo)
# after the mutation, so the existing session_to_payload / load_all_sessions path handles the round trip.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_persistence.py tests/test_api_contract.py -q`
Expected: PASS.

---

### Task 6: Final contract sweep and commit

**Files:**
- Modify: `tests/test_api_contract.py`
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_backfill_endpoint_is_session_scoped_and_does_not_require_case_ids(client):
    resp = client.post("/sessions/sess_demo/test-cases/backfill", json={})
    assert resp.status_code == 200
    payload = resp.json()["data"]
    assert "generated_test_cases" in payload
```

- [ ] **Step 2: Run the targeted suite**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py tests/test_session_persistence.py tests/test_structuring.py tests/test_protocol.py -q`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add src/api/models.py src/api/server.py src/structuring/__init__.py src/structuring/prompt.py tests/test_api_contract.py tests/test_session_confirmation_api.py tests/test_session_persistence.py tests/test_structuring.py tests/test_protocol.py
git commit -m "feat: add session test case backfill"
```


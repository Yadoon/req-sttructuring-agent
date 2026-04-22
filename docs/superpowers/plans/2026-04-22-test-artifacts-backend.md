# Test Artifacts Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add backend session endpoints to query test cases and atomic action plans, generate plans for selected cases, and export selected artifacts as JSON.

**Architecture:** Reuse the existing `RequirementDraft` and `AtomicActionPlanDraft` models instead of introducing a new artifact model. Add three session-scoped endpoints in the API layer: one read-only query endpoint, one mutating plan-generation endpoint, and one read-only export endpoint. The planner remains in `AtomicActionPlannerAgent`; the API coordinates selection, generation, persistence, and response shaping.

**Tech Stack:** FastAPI, Pydantic, existing `StructuringEngine`, existing `AtomicActionPlannerAgent`, existing session persistence helpers, pytest.

---

### Task 1: Add request and response contracts for test artifact endpoints

**Files:**
- Modify: `src/api/models.py`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Write the failing test**

```python
from api.models import TestArtifactsQueryResponse, GenerateTestPlansRequest, ExportTestArtifactsRequest


def test_test_artifact_request_models_expose_case_ids():
    assert GenerateTestPlansRequest.model_validate({"case_ids": ["TC-001"]}).case_ids == ["TC-001"]
    assert ExportTestArtifactsRequest.model_validate({"case_ids": ["TC-001"]}).case_ids == ["TC-001"]


def test_test_artifact_query_response_includes_table_fields():
    payload = TestArtifactsQueryResponse.model_validate(
        {
            "session_id": "sess_demo",
            "status": "need_more_info",
            "document_summary": {"present": True, "test_cases": 1, "atomic_action_plans": 1},
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                    "test_level": "ui",
                    "priority": "P1",
                    "type": "positive",
                    "plan_present": True,
                    "plan_id": "AP-001",
                    "plan_title": "签到成功 execution path",
                }
            ],
            "atomic_action_plans": [
                {
                    "plan_id": "AP-001",
                    "case_id": "TC-001",
                    "title": "签到成功 execution path",
                    "route_steps": [],
                    "branch_rules": [],
                    "fallback_steps": [],
                    "expected_outcomes": [],
                }
            ],
        }
    )

    assert payload.session_id == "sess_demo"
    assert payload.test_cases[0].plan_present is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: fail because the request/response models do not yet exist.

- [ ] **Step 3: Write minimal implementation**

```python
from pydantic import BaseModel, Field


class GenerateTestPlansRequest(BaseModel):
    case_ids: list[str] = Field(default_factory=list)


class ExportTestArtifactsRequest(BaseModel):
    case_ids: list[str] = Field(default_factory=list)


class TestCaseArtifactRow(BaseModel):
    case_id: str
    title: str
    test_level: str
    priority: str
    type: str
    plan_present: bool = False
    plan_id: str | None = None
    plan_title: str | None = None


class AtomicActionPlanArtifactRow(BaseModel):
    plan_id: str
    case_id: str | None = None
    title: str
    route_steps: list[dict] = Field(default_factory=list)
    branch_rules: list[dict] = Field(default_factory=list)
    fallback_steps: list[dict] = Field(default_factory=list)
    expected_outcomes: list[str] = Field(default_factory=list)


class TestArtifactsQueryResponse(BaseModel):
    session_id: str
    status: str
    document_summary: dict
    test_cases: list[TestCaseArtifactRow] = Field(default_factory=list)
    atomic_action_plans: list[AtomicActionPlanArtifactRow] = Field(default_factory=list)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: PASS.

---

### Task 2: Add backend helpers to build and match test artifact rows

**Files:**
- Modify: `src/api/server.py`
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Write the failing test**

```python
def test_test_artifact_rows_map_plans_by_case_id():
    # Build a session fixture with two test cases and one matching plan.
    # Assert the query helper marks one row plan_present=True and the other False.
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: fail until the row-matching helper exists.

- [ ] **Step 3: Write minimal implementation**

```python
def _atomic_plan_by_case_id(document) -> dict[str, dict]:
    plans = {}
    if document is None:
        return plans
    payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else {}
    for plan in payload.get("atomic_action_plans") or []:
        if isinstance(plan, dict) and plan.get("case_id"):
            plans[str(plan["case_id"])] = plan
    return plans


def _test_case_artifact_rows(document) -> list[dict]:
    payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else {}
    plans = _atomic_plan_by_case_id(document)
    rows = []
    for case in payload.get("test_cases") or []:
        if not isinstance(case, dict):
            continue
        plan = plans.get(case.get("case_id"))
        rows.append(
            {
                "case_id": case.get("case_id"),
                "title": case.get("title"),
                "test_level": case.get("test_level"),
                "priority": case.get("priority"),
                "type": case.get("type"),
                "plan_present": plan is not None,
                "plan_id": plan.get("plan_id") if plan else None,
                "plan_title": plan.get("title") if plan else None,
            }
        )
    return rows
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: PASS.

---

### Task 3: Implement `GET /sessions/{session_id}/test-artifacts`

**Files:**
- Modify: `src/api/server.py`
- Test: `tests/test_api_contract.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_get_test_artifacts_returns_cases_and_plans(client, session_store):
    resp = client.get("/sessions/sess_demo/test-artifacts")
    payload = resp.json()["data"]
    assert payload["session_id"] == "sess_demo"
    assert "test_cases" in payload
    assert "atomic_action_plans" in payload
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: fail because the endpoint does not exist.

- [ ] **Step 3: Write minimal implementation**

```python
@app.get("/sessions/{session_id}/test-artifacts", response_model=ApiResponse)
def get_test_artifacts(session_id: str):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    document = convo.document
    payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else {}
    plan_map = _atomic_plan_by_case_id(document)
    test_cases = _test_case_artifact_rows(document)
    atomic_action_plans = [plan for plan in payload.get("atomic_action_plans") or [] if isinstance(plan, dict)]
    return _ok({
        "session_id": session_id,
        "status": getattr(convo._coordinator.context, "stage", "start"),
        "document_summary": _document_summary(document),
        "test_cases": test_cases,
        "atomic_action_plans": atomic_action_plans,
    })
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: PASS.

---

### Task 4: Implement `POST /sessions/{session_id}/test-plans`

**Files:**
- Modify: `src/api/server.py`
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_api_contract.py`
- Test: `tests/test_structuring.py`
- Test: `tests/test_session_persistence.py`

- [ ] **Step 1: Write the failing test**

```python
def test_generate_test_plans_writes_back_and_persists(client, session_store, tmp_path):
    resp = client.post("/sessions/sess_demo/test-plans", json={"case_ids": ["TC-001"]})
    payload = resp.json()["data"]
    assert payload["generated_case_ids"] == ["TC-001"]
    assert payload["atomic_action_plans"][0]["case_id"] == "TC-001"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_persistence.py -q`
Expected: fail until the endpoint exists and persists the updated document.

- [ ] **Step 3: Write minimal implementation**

```python
@app.post("/sessions/{session_id}/test-plans", response_model=ApiResponse)
def generate_test_plans(session_id: str, req: GenerateTestPlansRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if not req.case_ids:
        raise HTTPException(status_code=400, detail="case_ids is required")

    result = engine.generate_test_plans(session=convo, case_ids=req.case_ids)
    _persist_session(session_id, convo)
    return _ok({
        "session_id": session_id,
        **result,
    })
```

```python
def generate_test_plans(self, *, session, case_ids: list[str]) -> dict:
    context = getattr(getattr(session, "_coordinator", None), "context", None)
    if context is None or context.document is None:
        raise ValueError("session document is required")
    # Resolve selected cases, plan each one, write back into atomic_action_plans, return generated/skipped/failed.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_structuring.py tests/test_session_persistence.py -q`
Expected: PASS.

---

### Task 5: Implement `POST /sessions/{session_id}/test-artifacts/export`

**Files:**
- Modify: `src/api/server.py`
- Test: `tests/test_api_contract.py`

- [ ] **Step 1: Write the failing test**

```python
def test_export_test_artifacts_returns_selected_cases_only(client):
    resp = client.post("/sessions/sess_demo/test-artifacts/export", json={"case_ids": ["TC-001"]})
    payload = resp.json()["data"]
    assert [case["case_id"] for case in payload["test_cases"]] == ["TC-001"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: fail because the export endpoint does not exist.

- [ ] **Step 3: Write minimal implementation**

```python
@app.post("/sessions/{session_id}/test-artifacts/export", response_model=ApiResponse)
def export_test_artifacts(session_id: str, req: ExportTestArtifactsRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if not req.case_ids:
        raise HTTPException(status_code=400, detail="case_ids is required")

    result = engine.export_test_artifacts(session=convo, case_ids=req.case_ids)
    return _ok({
        "session_id": session_id,
        **result,
    })
```

```python
def export_test_artifacts(self, *, session, case_ids: list[str]) -> dict:
    context = getattr(getattr(session, "_coordinator", None), "context", None)
    if context is None or context.document is None:
        raise ValueError("session document is required")
    # Filter test_cases and atomic_action_plans by requested case_ids and return both arrays separately.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py -q`
Expected: PASS.

---

### Task 6: Add persistence and restart coverage for generated plans

**Files:**
- Modify: `tests/test_session_persistence.py`
- Modify: `tests/test_session_restore.py`
- Modify: `tests/test_structuring.py`

- [ ] **Step 1: Write the failing test**

```python
def test_generated_atomic_action_plans_survive_round_trip(tmp_path):
    ...
    assert restored.document.atomic_action_plans[0].case_id == "TC-001"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_persistence.py tests/test_session_restore.py -q`
Expected: fail until the new endpoint writes the generated plans into persisted context.

- [ ] **Step 3: Write minimal implementation**

```python
# No new storage layer is needed. Ensure the API always calls _persist_session after generation,
# and that session_to_payload / payload_to_context already serialize atomic_action_plans.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_persistence.py tests/test_session_restore.py -q`
Expected: PASS.

---

### Task 7: Final API contract sweep

**Files:**
- Modify: `tests/test_api_contract.py`
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_test_artifact_endpoints_are_session_scoped(client):
    ...
```

- [ ] **Step 2: Run the full targeted suite**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py tests/test_session_persistence.py tests/test_structuring.py -q`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add src/api/server.py src/structuring/__init__.py src/api/models.py tests/test_api_contract.py tests/test_session_persistence.py tests/test_session_restore.py tests/test_structuring.py
git commit -m "feat: add backend test artifact endpoints"
```


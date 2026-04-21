# Session Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist structured conversation sessions to JSON files so backend restarts do not lose session state, while keeping `close` as a logical delete and `archive` as a recoverable preserved state.

**Architecture:** Keep the current in-memory `session_store` for request handling, but add a small persistence layer that serializes each session's coordinator context to `data/sessions/<session_id>.json`. Load all persisted sessions on startup, and save after every state-changing action. Keep workflow state separate from lifecycle state so the UI can hide `closed` sessions by default without physically deleting them.

**Tech Stack:** Python 3.11, FastAPI, Pydantic, JSON files, pytest.

---

### Task 1: Define Persisted Session Shape

**Files:**
- Modify: `src/api/coordinator.py`
- Modify: `tests/test_coordinator.py`

- [ ] **Step 1: Write the failing test**

```python
from api.coordinator import SharedContext

def test_shared_context_can_round_trip_through_json_shape():
    context = SharedContext(
        session_id="sess_001",
        skill_name="gift_pack",
        stage="need_more_info",
        archive_state="open",
        round=2,
        last_user_input="补充时间",
        similar_cases=[{"id": "case_1"}],
    )

    payload = context.model_dump()

    assert payload["session_id"] == "sess_001"
    assert payload["stage"] == "need_more_info"
    assert payload["archive_state"] == "open"
    assert payload["round"] == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_coordinator.py::test_shared_context_can_round_trip_through_json_shape -q`
Expected: FAIL if `SharedContext` is not yet treated as the canonical persisted shape or if the test reveals missing persistence-friendly fields.

- [ ] **Step 3: Write minimal implementation**

```python
@dataclass
class SharedContext:
    session_id: str | None = None
    skill_name: str | None = None
    stage: str = "start"
    target_schema: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    pending_items: list[PendingItem] = field(default_factory=list)
    conversation_history: list[dict] = field(default_factory=list)
    archive_state: str = "open"
    round: int = 0
    last_user_input: str | None = None
    similar_cases: list[dict] = field(default_factory=list)
    suggestion_cache: dict[str, dict] = field(default_factory=dict)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_coordinator.py::test_shared_context_can_round_trip_through_json_shape -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/coordinator.py tests/test_coordinator.py
git commit -m "feat: prepare shared context for persistence"
```

### Task 2: Add JSON Session Persistence Helpers

**Files:**
- Create: `src/api/session_persistence.py`
- Modify: `src/api/server.py`
- Create: `tests/test_session_persistence.py`

- [ ] **Step 1: Write the failing test**

```python
from api.session_persistence import save_session_payload, load_session_payload

def test_session_persistence_round_trip(tmp_path):
    payload = {
        "session_id": "sess_001",
        "stage": "need_more_info",
        "archive_state": "open",
        "round": 2,
        "conversation_history": [{"role": "user", "content": "补充时间"}],
    }

    path = tmp_path / "sess_001.json"
    save_session_payload(path, payload)
    loaded = load_session_payload(path)

    assert loaded["session_id"] == "sess_001"
    assert loaded["stage"] == "need_more_info"
    assert loaded["round"] == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_persistence.py::test_session_persistence_round_trip -q`
Expected: FAIL because the helper module does not exist yet.

- [ ] **Step 3: Write minimal implementation**

```python
from __future__ import annotations

import json
from pathlib import Path

def save_session_payload(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

def load_session_payload(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_persistence.py::test_session_persistence_round_trip -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/session_persistence.py tests/test_session_persistence.py src/api/server.py
git commit -m "feat: add json session persistence helpers"
```

### Task 3: Persist Sessions on Lifecycle Changes

**Files:**
- Modify: `src/api/server.py`
- Modify: `src/api/coordinator.py`
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_close_marks_session_closed_without_deleting_file(tmp_path, monkeypatch):
    ...
    resp = client.post("/sessions/sess_test/close")
    assert resp.status_code == 200
    assert resp.json()["status"] == "closed"
    assert session_file.exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_close_marks_session_closed_without_deleting_file -q`
Expected: FAIL because close currently removes the session from memory only and does not persist a closed record.

- [ ] **Step 3: Write minimal implementation**

```python
def close_session(session_id: str):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.close()
    persist_session(session_id, convo)
    return SessionCloseResponse(session_id=session_id, status="closed")
```

And add a `close()` method to the coordinator:

```python
def close(self) -> None:
    self.context.archive_state = "closed"
    self.set_stage("closed")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_close_marks_session_closed_without_deleting_file -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/server.py src/api/coordinator.py tests/test_session_confirmation_api.py
git commit -m "feat: make close a logical delete"
```

### Task 4: Restore Sessions on Startup

**Files:**
- Modify: `src/api/server.py`
- Modify: `src/api/session_persistence.py`
- Create: `tests/test_session_restore.py`

- [ ] **Step 1: Write the failing test**

```python
def test_restore_sessions_loads_persisted_sessions(tmp_path, monkeypatch):
    ...
    restored = load_all_sessions(data_dir)
    assert "sess_001" in restored
    assert restored["sess_001"]._coordinator.context.stage == "need_more_info"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_restore.py::test_restore_sessions_loads_persisted_sessions -q`
Expected: FAIL because startup restore does not exist yet.

- [ ] **Step 3: Write minimal implementation**

```python
def load_all_sessions(data_dir: Path) -> dict[str, StructuredConversation]:
    sessions = {}
    for path in data_dir.glob("*.json"):
        payload = load_session_payload(path)
        sessions[payload["session_id"]] = restore_conversation(payload)
    return sessions
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_restore.py::test_restore_sessions_loads_persisted_sessions -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/server.py src/api/session_persistence.py tests/test_session_restore.py
git commit -m "feat: restore sessions from disk on startup"
```

### Task 5: Wire UI Visibility to Lifecycle State

**Files:**
- Modify: `frontend/state.js`
- Modify: `frontend/renderers.js`
- Modify: `frontend/app.js`
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_closed_sessions_are_hidden_from_active_workspace():
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_closed_sessions_are_hidden_from_active_workspace -q`
Expected: FAIL because the UI still treats lifecycle state and workflow state as one field.

- [ ] **Step 3: Write minimal implementation**

```javascript
function renderSessionCards() {
  const { active, archived, closed } = renderSessionList(...);
  refs.sessionList.innerHTML = active;
  refs.archivedSessionList.innerHTML = archived;
  refs.closedSessionList.innerHTML = closed;
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py::test_closed_sessions_are_hidden_from_active_workspace -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/state.js frontend/renderers.js frontend/app.js tests/test_session_confirmation_api.py
git commit -m "feat: hide closed sessions from active workspace"
```

### Task 6: Review and Verify End-to-End

**Files:**
- Modify: any files touched above as needed
- Test: `tests/test_session_confirmation_api.py`, `tests/test_session_restore.py`, `tests/test_session_persistence.py`

- [ ] **Step 1: Run the full relevant test slice**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py tests/test_session_restore.py tests/test_session_persistence.py -q`
Expected: all tests pass.

- [ ] **Step 2: Verify manual restart behavior**

Run the backend, create a session, restart the backend, and confirm the session still appears in the UI and can continue from the persisted state.

- [ ] **Step 3: Commit final integration**

```bash
git add .
git commit -m "feat: persist structured sessions across restarts"
```

## Coverage Check

- Workflow states: covered by Tasks 1, 3, and 5.
- Lifecycle states: covered by Tasks 3 and 5.
- Logical delete semantics for `close`: covered by Task 3.
- Archive persistence: covered by Task 3.
- Startup restore: covered by Task 4.
- JSON file persistence: covered by Task 2.


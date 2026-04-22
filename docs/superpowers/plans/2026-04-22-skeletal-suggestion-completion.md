# Skeletal Suggestion Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let `suggest-final` accept a lightweight LLM skeleton internally while still returning a complete `RequirementDraft` to the API and frontend.

**Architecture:** The model will only generate a skeletal `suggested_document` object. The backend will expand that skeleton into a full `RequirementDraft` using the existing normalization, ID filling, metadata filling, and sanitization helpers before computing diff/gap metadata and returning the response. The API contract stays complete for consumers; only the internal generation path becomes lighter.

**Tech Stack:** FastAPI, Pydantic, existing `StructuringEngine`, existing `LLMJSONTrace` flow, pytest.

---

### Task 1: Keep the suggestion tool schema skeletal but explicit

**Files:**
- Modify: `src/structuring/prompt.py`
- Test: `tests/test_suggestion_prompt.py`
- Test: `tests/test_testing_contract.py`

- [ ] **Step 1: Write the failing test**

```python
from structuring.prompt import build_suggestion_prompt, build_suggestion_tool_spec


def test_suggestion_tool_spec_only_requires_suggested_document():
    spec = build_suggestion_tool_spec()
    props = spec["parameters"]["properties"]
    assert set(props) == {"suggested_document"}
    assert props["suggested_document"]["type"] == "object"


def test_suggestion_prompt_still_warns_about_empty_tool_args():
    messages = build_suggestion_prompt(
        {"schema_version": "draft"},
        scope="all",
        strictness="balanced",
        include_test_cases=True,
        include_logic=True,
        session_id="sess_demo",
        current_stage="draft_requirement",
        skill_name="gift_pack",
    )
    text = "\n".join(message["content"] for message in messages)
    assert "empty tool argument object {} is invalid" in text.lower()
    assert "skeletal draft" in text.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_suggestion_prompt.py tests/test_testing_contract.py -q`
Expected: fail if the schema or prompt is still describing the old full-draft contract.

- [ ] **Step 3: Write minimal implementation**

```python
class SuggestionToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suggested_document: dict


def build_suggestion_tool_spec() -> dict:
    return {
        "name": "suggest-final",
        "description": "Generate a skeletal candidate requirement document. Return only suggested_document; the backend completes and validates it.",
        "parameters": {
            "type": "object",
            "properties": {
                "suggested_document": {"type": "object", "description": "Skeletal candidate requirement document."},
            },
            "required": ["suggested_document"],
            "additionalProperties": False,
        },
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_suggestion_prompt.py tests/test_testing_contract.py -q`
Expected: PASS.

---

### Task 2: Add a backend completer that turns skeletons into full drafts

**Files:**
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_suggestion_two_phase.py`

- [ ] **Step 1: Write the failing test**

```python
from types import SimpleNamespace

from structuring import StructuringEngine
from structuring.schema import RequirementDraft


def test_suggest_final_completes_skeleton_into_full_draft(monkeypatch):
    current = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
        }
    )
    engine = StructuringEngine(None, None, None)
    session = SimpleNamespace(
        document=current,
        _coordinator=SimpleNamespace(
            context=SimpleNamespace(
                session_id="sess_demo",
                stage="draft_requirement",
                skill_name="gift_pack",
                document=current,
                suggestion_cache={},
            )
        ),
    )
    monkeypatch.setattr(
        engine,
        "_extract_json_trace",
        lambda _messages: SimpleNamespace(
            parsed={"suggested_document": {"schema_version": "draft", "activity": {"name": "monthly gift pack"}, "source_facts": [{"text": "monthly gift pack"}]}},
            raw_response="{}",
            parse_error=None,
        ),
    )

    result = engine.suggest_final(session=session)
    assert result["status"] == "suggested"
    assert result["suggested_document"]["metadata"]["project_id"] == "demo"
    assert result["suggested_document"]["derived_logic"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py::test_suggest_final_completes_skeleton_into_full_draft -q`
Expected: fail until the backend has a dedicated completion step.

- [ ] **Step 3: Write minimal implementation**

```python
def _complete_suggestion_document(self, current_payload: dict, skeleton: dict, *, skill_name: str, strictness: str, scope: str, include_test_cases: bool, include_logic: bool) -> dict:
    completed = self._coerce_suggestion_to_draft(
        current_payload,
        skeleton,
        skill_name=skill_name,
        strictness=strictness,
        scope=scope,
        include_test_cases=include_test_cases,
        include_logic=include_logic,
    )
    completed = self._sanitize_final_draft_document(completed)
    return completed
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py::test_suggest_final_completes_skeleton_into_full_draft -q`
Expected: PASS.

---

### Task 3: Reconnect `suggest_final()` to return a complete draft

**Files:**
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_suggestion_two_phase.py`
- Test: `tests/test_suggestion_strictness.py`

- [ ] **Step 1: Write the failing test**

```python
def test_suggest_final_returns_complete_document_fields(monkeypatch):
    # Reuse the skeletal response from Task 2.
    ...
    assert result["suggested_document"]["checkin"] is not None
    assert result["suggested_document"]["test_cases"] == []
    assert result["suggested_document"]["atomic_action_plans"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py tests/test_suggestion_strictness.py -q`
Expected: fail if `suggest_final()` still returns the raw skeleton or old strict rejection behavior.

- [ ] **Step 3: Write minimal implementation**

```python
suggested_payload = self._complete_suggestion_document(
    current_payload,
    suggested_payload,
    skill_name=skill_name,
    strictness=strictness,
    scope=scope,
    include_test_cases=include_test_cases,
    include_logic=include_logic,
)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_suggestion_two_phase.py tests/test_suggestion_strictness.py -q`
Expected: PASS.

---

### Task 4: Keep API and cache payloads complete

**Files:**
- Modify: `src/api/server.py`
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_api_contract.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_suggest_final_api_returns_complete_document(client):
    resp = client.post("/sessions/demo/suggest-final")
    payload = resp.json()
    assert payload["suggested_document"]["metadata"]
    assert "test_cases" in payload["suggested_document"]
    assert "atomic_action_plans" in payload["suggested_document"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: fail if the API still exposes only a partial skeleton.

- [ ] **Step 3: Write minimal implementation**

```python
result = engine.suggest_final(...)
return {
    "session_id": result["session_id"],
    "status": result["status"],
    "current_stage": result["current_stage"],
    "current_document": result["current_document"],
    "suggested_document": result["suggested_document"],
    "diff_summary": result["diff_summary"],
    "remaining_gaps": result["remaining_gaps"],
    "confidence": result["confidence"],
    "notes": result["notes"],
    "needs_confirmation": result["needs_confirmation"],
    "suggestion_id": result["suggestion_id"],
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_api_contract.py tests/test_session_confirmation_api.py -q`
Expected: PASS.

---

### Task 5: Remove the now-invalid strictness test expectation

**Files:**
- Modify: `tests/test_suggestion_strictness.py`

- [ ] **Step 1: Write the failing test**

```python
def test_suggest_final_accepts_skeletal_document(monkeypatch):
    # model returns only a skeletal suggested_document
    ...
    assert result["status"] == "suggested"
    assert result["suggested_document"]["metadata"]["project_id"] == "demo"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_suggestion_strictness.py -q`
Expected: fail until the strict rejection assertion is replaced.

- [ ] **Step 3: Write minimal implementation**

```python
assert result["status"] == "suggested"
assert result["suggested_document"]["metadata"]["project_id"] == "demo"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_suggestion_strictness.py -q`
Expected: PASS.

---

### Task 6: Verify the full suggestion flow end to end

**Files:**
- Modified files from Tasks 1-5

- [ ] **Step 1: Review the diff for scope**

Confirm the only behavioral change is that the model can emit a skeleton while the backend still returns a complete `RequirementDraft`.

- [ ] **Step 2: Run the focused regression set**

Run:

```bash
poetry run python -m pytest tests/test_suggestion_prompt.py tests/test_testing_contract.py tests/test_suggestion_two_phase.py tests/test_suggest_final_diff_shape.py tests/test_suggest_final_atomic_action_plans.py tests/test_structuring.py tests/test_suggestion_strictness.py tests/test_api_contract.py tests/test_session_confirmation_api.py -q
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add src/structuring/__init__.py src/structuring/prompt.py src/api/server.py tests/test_suggestion_prompt.py tests/test_testing_contract.py tests/test_suggestion_two_phase.py tests/test_suggestion_strictness.py tests/test_api_contract.py tests/test_session_confirmation_api.py docs/superpowers/plans/2026-04-22-skeletal-suggestion-completion.md
git commit -m "feat: complete skeletal suggestions in backend"
```

## Spec Coverage Check

- Skeleton-only LLM output: Tasks 1-2
- Backend completion into full `RequirementDraft`: Tasks 2-4
- API response stays complete: Task 4
- Strictness expectations updated to the new contract: Task 5
- Regression verification: Task 6


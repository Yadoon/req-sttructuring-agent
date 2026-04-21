# Smart Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `suggest-final` into a real LLM-backed completion flow that reads the current draft document, produces a final candidate, and lets the user accept it.

**Architecture:** Keep the current session/document model. The draft document remains the single primary input to smart completion. The backend will build a completion prompt from that draft, call the model once, validate the response, cache the candidate in the session, and return diff/gap metadata to the frontend.

**Tech Stack:** FastAPI, Pydantic, existing `StructuringEngine`, existing `LLMClient`, pytest, existing frontend fetch/render flow.

---

### Task 1: Add prompt builders for smart completion

**Files:**
- Modify: `src/structuring/prompt.py`
- Test: `tests/test_smart_completion_prompt.py`

- [ ] **Step 1: Write the failing test**

```python
from structuring.prompt import build_suggestion_prompt
from structuring.protocol import PromptContext
from structuring.schema import RequirementDraft


def test_build_suggestion_prompt_uses_draft_as_primary_input():
    context = PromptContext(
        skill_name="gift_pack",
        skill_spec={"name": "gift_pack"},
        current_document=RequirementDraft.model_validate({"schema_version": "draft"}),
        pending_items=[],
        conversation_history=[],
        similar_cases=[],
    )

    messages = build_suggestion_prompt(
        context,
        scope="all",
        strictness="balanced",
        include_test_cases=True,
        include_logic=True,
    )

    assert messages[0]["role"] == "system"
    assert "final-schema completion engine" in messages[0]["content"]
    assert messages[1]["role"] == "user"
    assert '"scope": "all"' in messages[1]["content"]
    assert '"document"' in messages[1]["content"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_smart_completion_prompt.py -q`
Expected: fail because `build_suggestion_prompt` does not yet exist or does not emit the required content.

- [ ] **Step 3: Write minimal implementation**

```python
def build_suggestion_prompt(context, *, scope="all", strictness="balanced", include_test_cases=True, include_logic=True):
    system = "You are a final-schema completion engine.\n..."
    user = json.dumps({...}, ensure_ascii=False, indent=2)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_smart_completion_prompt.py -q`
Expected: PASS.

---

### Task 2: Implement LLM-backed `suggest_final` in the engine

**Files:**
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_smart_completion_engine.py`

- [ ] **Step 1: Write the failing test**

```python
from structuring import StructuringEngine
from structuring.schema import RequirementDraft


class FakeAI:
    def chat_with_tool(self, *_args, **_kwargs):
        return {
            "status": "suggested",
            "suggested_document": {"schema_version": "draft"},
            "diff_summary": [],
            "remaining_gaps": [],
            "confidence": 0.9,
            "notes": [],
            "assumptions": [],
        }


def test_suggest_final_returns_candidate_and_caches_it(engine_with_fake_ai):
    session = engine_with_fake_session(document=RequirementDraft.model_validate({"schema_version": "draft"}))
    result = engine_with_fake_ai.suggest_final(session=session, scope="all", strictness="balanced")
    assert result["status"] == "suggested"
    assert result["suggested_document"]["schema_version"] == "draft"
    assert result["suggestion_id"]
    assert result["suggestion_id"] in session._coordinator.context.suggestion_cache
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: fail because `suggest_final()` still behaves like the placeholder implementation or does not cache results.

- [ ] **Step 3: Write minimal implementation**

```python
def suggest_final(self, *, session, scope="all", strictness="balanced", include_test_cases=True, include_logic=True) -> dict:
    context = getattr(getattr(session, "_coordinator", None), "context", None)
    current_document = getattr(session, "document", None) or getattr(context, "document", None)
    prompt_context = PromptContext(...)
    messages = build_suggestion_prompt(prompt_context, scope=scope, strictness=strictness, include_test_cases=include_test_cases, include_logic=include_logic)
    trace = self._extract_json_trace(messages)
    normalized = self._normalize_suggestion_payload(...)
    suggestion_id = f"sug_{uuid4().hex[:12]}"
    context.suggestion_cache[suggestion_id] = {...}
    return {...}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: PASS.

---

### Task 3: Wire API responses to the new engine result

**Files:**
- Modify: `src/api/server.py`
- Test: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_suggest_final_returns_suggestion_id_and_candidate(client, session_store):
    resp = client.post("/sessions/sess_suggest/suggest-final")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "suggested"
    assert payload["suggestion_id"]
    assert payload["suggested_document"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py -q`
Expected: fail if response does not include the new structured completion fields.

- [ ] **Step 3: Write minimal implementation**

```python
@app.post("/sessions/{session_id}/suggest-final", response_model=SuggestFinalResponse)
def suggest_final(session_id: str, req: SuggestFinalRequest | None = None):
    ...
    result = engine.suggest_final(...)
    return SuggestFinalResponse(
        session_id=session_id,
        status=result.get("status", "suggested"),
        current_stage=result.get("current_stage", _conversation_payload(convo)["status"]),
        current_document=result.get("current_document"),
        suggested_document=result.get("suggested_document"),
        diff_summary=result.get("diff_summary", []),
        remaining_gaps=result.get("remaining_gaps", []),
        confidence=result.get("confidence"),
        notes=result.get("notes", []),
        needs_confirmation=result.get("needs_confirmation", True),
        suggestion_id=result.get("suggestion_id"),
        llm_raw_response=result.get("llm_raw_response"),
        llm_parse_error=result.get("llm_parse_error"),
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_session_confirmation_api.py -q`
Expected: PASS.

---

### Task 4: Keep apply-suggestion as a pure merge of the cached candidate

**Files:**
- Modify: `src/structuring/__init__.py`
- Test: `tests/test_smart_completion_engine.py`

- [ ] **Step 1: Write the failing test**

```python
def test_apply_suggestion_reads_cached_candidate(session_with_cached_suggestion):
    result = engine.apply_suggestion(session=session_with_cached_suggestion, suggestion_id="sug_demo")
    assert result["status"] == "applied"
    assert result["document"]["schema_version"] == "draft"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: fail if `apply_suggestion()` still requires only raw suggestion payload or does not consult cache.

- [ ] **Step 3: Write minimal implementation**

```python
def apply_suggestion(self, *, session, suggested_document=None, suggestion_id=None) -> dict:
    context = getattr(getattr(session, "_coordinator", None), "context", None)
    if suggested_document is None:
        cached = context.suggestion_cache.get(suggestion_id)
        suggested_document = cached["suggested_document"]
    merged = merge_requirement_draft(current_document, suggested_document)
    ...
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: PASS.

---

### Task 5: Keep the frontend behavior unchanged except for richer completion results

**Files:**
- Modify: `frontend/app.js`
- Modify: `frontend/renderers.js`
- Test: manual browser verification

- [ ] **Step 1: Verify the current buttons already call the endpoints**

The frontend already wires:

- `suggest-final`
- `apply-suggestion`

No new button work is required for the first implementation pass.

- [ ] **Step 2: Render `suggestion_id` and model confidence**

Add the new fields to the suggestion panel so users can see which candidate is cached and how confident the model was.

```javascript
// In the suggestion panel render path, show:
// - suggestion_id
// - confidence
// - remaining_gaps count
```

- [ ] **Step 3: Manually verify the flow**

Run the app, create a session, click `智能补全`, verify:

- a candidate appears
- `diff_summary` is populated
- `remaining_gaps` is populated
- `接受补全` applies the cached candidate

---

### Task 6: Add regression tests for invalid or partial model responses

**Files:**
- Modify: `tests/test_smart_completion_engine.py`
- Modify: `tests/test_session_confirmation_api.py`

- [ ] **Step 1: Write the failing test**

```python
def test_suggest_final_handles_invalid_llm_json(session_with_bad_ai):
    result = engine.suggest_final(session=session_with_bad_ai)
    assert result["status"] == "invalid"
    assert result["llm_parse_error"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: fail until the engine returns structured invalid output.

- [ ] **Step 3: Write minimal implementation**

```python
if trace.parse_error:
    return {
        "status": "invalid",
        ...
        "llm_parse_error": trace.parse_error,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `poetry run python -m pytest tests/test_smart_completion_engine.py -q`
Expected: PASS.

---

### Task 7: Commit the implementation

**Files:**
- All files changed in Tasks 1-6

- [ ] **Step 1: Review the diff for scope**

Check that the implementation only covers smart completion and does not change unrelated session lifecycle behavior.

- [ ] **Step 2: Run the focused test suite**

Run:

```bash
poetry run python -m pytest tests/test_smart_completion_engine.py tests/test_session_confirmation_api.py tests/test_smart_completion_prompt.py -q
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add src/structuring/__init__.py src/structuring/prompt.py src/api/server.py src/api/coordinator.py frontend/app.js frontend/renderers.js tests/test_smart_completion_engine.py tests/test_session_confirmation_api.py tests/test_smart_completion_prompt.py
git commit -m "feat: implement LLM-backed smart completion"
```

## Spec Coverage Check

- Draft document as primary input: Tasks 1-2
- One-pass LLM completion: Tasks 1-2
- Candidate response and diff metadata: Tasks 2-3
- Caching suggestions in session: Task 2
- User-confirmed application: Task 4
- Frontend candidate display: Task 5
- Invalid response handling: Task 6


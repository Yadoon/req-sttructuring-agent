from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Literal

from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from api.coordinator import SharedContext
from api.conversation_structured import StructuredConversation, StructuredConversationState
from structuring.protocol import ExtractionResult, PendingItem
from structuring.schema import RequirementDocument, RequirementDraft

PERSIST_VERSION = 1


class PersistedSessionContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str | None = None
    skill_name: str | None = None
    stage: str = "start"
    target_schema: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    pending_items: list[PendingItem] = Field(default_factory=list)
    conversation_history: list[dict] = Field(default_factory=list)
    archive_state: str = "open"
    round: int = 0
    last_user_input: str | None = None
    similar_cases: list[dict] = Field(default_factory=list)
    suggestion_cache: dict[str, dict] = Field(default_factory=dict)
    latest_suggestion_id: str | None = None
    latest_suggestion: dict | None = None
    restored_from_legacy_draft: bool = False


class PersistedSessionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persist_version: Literal[1] = 1
    session_id: str
    session_state: Literal[
        "start",
        "draft_requirement",
        "confirm_requirement",
        "draft_test",
        "confirm_test",
        "archived",
        "closed",
        "extracting",
        "need_more_info",
        "complete",
        "invalid",
    ]
    session_round: int
    context: PersistedSessionContext = Field(default_factory=PersistedSessionContext)


def save_session_payload(path: Path, payload: dict) -> None:
    logger.info(
        "Saving session payload to disk: session_id={} session_state={} session_round={} context_document_present={}",
        payload.get("session_id"),
        payload.get("session_state"),
        payload.get("session_round"),
        bool((payload.get("context") or {}).get("document")),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_to_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def load_session_payload(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def session_to_payload(session_id: str, convo: StructuredConversation) -> dict[str, Any]:
    context = convo._coordinator.context
    logger.info(
        "Persisting session payload: session_id={} stage={} round={} document_summary={} pending_items={} history={} latest_suggestion_present={}",
        session_id,
        getattr(context, "stage", "start"),
        getattr(context, "round", 0),
        _document_summary(getattr(context, "document", None)),
        len(getattr(context, "pending_items", []) or []),
        len(getattr(context, "conversation_history", []) or []),
        getattr(context, "latest_suggestion", None) is not None,
    )
    return {
        "persist_version": PERSIST_VERSION,
        "session_id": session_id,
        "session_state": convo.state.value if hasattr(convo.state, "value") else str(convo.state),
        "session_round": convo.round,
        "context": _to_jsonable(context),
    }


def payload_to_context(payload: dict[str, Any]) -> SharedContext:
    payload = _preprocess_persisted_payload(payload)
    validated = PersistedSessionPayload.model_validate(payload)
    context_payload = validated.context.model_dump()
    document = context_payload.get("document")
    extraction = context_payload.get("extraction")
    pending_items = context_payload.get("pending_items") or []
    if isinstance(document, dict):
        document = _restore_document(document)
    if isinstance(extraction, dict):
        extraction = ExtractionResult.model_validate(extraction)
    pending_items = [PendingItem.model_validate(item) if isinstance(item, dict) else item for item in pending_items]
    logger.info(
        "Restoring session context: session_id={} stage={} round={} document_present={} document_summary={} pending_items={} history={}",
        validated.session_id,
        context_payload.get("stage", "start"),
        context_payload.get("round", 0),
        document is not None,
        _document_summary(document),
        len(pending_items),
        len(context_payload.get("conversation_history") or []),
    )
    return SharedContext(
        session_id=context_payload.get("session_id") or validated.session_id,
        skill_name=context_payload.get("skill_name"),
        stage=context_payload.get("stage", "start"),
        target_schema=context_payload.get("target_schema"),
        document=document,
        extraction=extraction,
        pending_items=pending_items,
        conversation_history=list(context_payload.get("conversation_history") or []),
        archive_state=context_payload.get("archive_state", "open"),
        round=context_payload.get("round", 0),
        last_user_input=context_payload.get("last_user_input"),
        similar_cases=list(context_payload.get("similar_cases") or []),
        suggestion_cache=dict(context_payload.get("suggestion_cache") or {}),
        restored_from_legacy_draft=bool(context_payload.get("restored_from_legacy_draft", False)),
    )


def restore_session(payload: dict[str, Any], engine, max_rounds: int = 100) -> StructuredConversation:
    from api.conversation_structured import StructuredConversation
    from api.coordinator import ConversationCoordinator

    convo = StructuredConversation(engine, max_rounds)
    convo._coordinator = ConversationCoordinator(getattr(engine, "_skills", None))
    convo._coordinator.context = payload_to_context(payload)
    logger.info(
        "Restored structured session: session_id={} stage={} document_present={} document_summary={}",
        convo._coordinator.context.session_id,
        convo._coordinator.context.stage,
        convo._coordinator.context.document is not None,
        _document_summary(convo._coordinator.context.document),
    )
    return convo


def load_all_sessions(data_dir: Path, engine, max_rounds: int = 100) -> dict[str, StructuredConversation]:
    sessions: dict[str, StructuredConversation] = {}
    if not data_dir.exists():
        return sessions
    for path in data_dir.glob("*.json"):
        try:
            payload = load_session_payload(path)
            validated = PersistedSessionPayload.model_validate(payload)
            sessions[validated.session_id] = restore_session(validated.model_dump(), engine, max_rounds=max_rounds)
        except ValidationError as exc:
            logger.warning("Skipping invalid persisted session {}: {}", path, exc)
        except Exception as exc:
            logger.warning("Skipping unreadable persisted session {}: {}", path, exc)
    return sessions


def _to_jsonable(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (RequirementDraft, RequirementDocument, ExtractionResult, PendingItem)):
        return value.model_dump(mode="json")
    if is_dataclass(value):
        return _to_jsonable(asdict(value))
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "__dict__"):
        return _to_jsonable(vars(value))
    return value


def _restore_document(payload: dict) -> RequirementDraft | RequirementDocument:
    if payload.get("schema_version") == "draft":
        return RequirementDraft.model_validate(_migrate_requirement_draft_payload(payload))
    return RequirementDocument.model_validate(payload)


def _preprocess_persisted_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    normalized = json.loads(json.dumps(payload, ensure_ascii=False))
    context = normalized.get("context")
    if isinstance(context, dict):
        document = context.get("document")
        if isinstance(document, dict) and document.get("schema_version") == "draft":
            migrated = _migrate_requirement_draft_payload(document)
            context["restored_from_legacy_draft"] = True
            logger.info(
                "Migrated persisted draft session: session_id={} test_cases={} migrated_test_cases={} document_summary_before={} document_summary_after={}",
                normalized.get("session_id"),
                len(document.get("test_cases") or []),
                len(migrated.get("test_cases") or []),
                _document_summary(document),
                _document_summary(migrated),
            )
            context["document"] = migrated
        elif isinstance(document, dict):
            logger.info(
                "Loaded persisted non-draft document: session_id={} document_summary={}",
                normalized.get("session_id"),
                _document_summary(document),
            )
        if "restored_from_legacy_draft" not in context:
            context["restored_from_legacy_draft"] = False
    return normalized


def _migrate_requirement_draft_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        return {}
    migrated = json.loads(json.dumps(payload, ensure_ascii=False))
    test_cases = migrated.get("test_cases")
    if isinstance(test_cases, list):
        migrated["test_cases"] = [_migrate_test_case_draft(item) for item in test_cases if isinstance(item, dict)]
    atomic_action_plans = migrated.get("atomic_action_plans")
    if isinstance(atomic_action_plans, list):
        migrated["atomic_action_plans"] = [_migrate_atomic_action_plan_draft(item) for item in atomic_action_plans if isinstance(item, dict)]
    return migrated


def _migrate_test_case_draft(case: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(case)
    if migrated.get("test_level") == "auto":
        migrated["test_level"] = "ui"
    if not migrated.get("type"):
        migrated["type"] = "unspecified"
    preconditions = migrated.get("preconditions")
    if isinstance(preconditions, list):
        migrated["preconditions"] = [_migrate_precondition_draft(item) for item in preconditions if isinstance(item, dict)]
    steps = migrated.get("steps")
    if isinstance(steps, list):
        migrated["steps"] = [_migrate_test_step_draft(item) for item in steps if isinstance(item, dict)]
    assertions = migrated.get("assertions")
    if isinstance(assertions, list):
        migrated["assertions"] = [_migrate_test_assertion_draft(item) for item in assertions if isinstance(item, dict)]
    return migrated


def _migrate_precondition_draft(item: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(item)
    migrated.setdefault("kind", "account_state")
    migrated.setdefault("scope", "test_case")
    if not migrated.get("value"):
        migrated["value"] = migrated.get("description") or migrated.get("target") or migrated.get("text") or ""
    migrated.setdefault("must_be_true", True)
    migrated.setdefault("blocking", True)
    migrated.setdefault("priority", "high")
    migrated.setdefault("notes", [])
    return migrated


def _migrate_test_step_draft(item: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(item)
    migrated.setdefault("kind", "click")
    migrated.setdefault("scope", "test_case")
    if not migrated.get("action"):
        migrated["action"] = migrated.get("description") or migrated.get("target") or "click"
    migrated.setdefault("must_be_true", True)
    migrated.setdefault("blocking", True)
    migrated.setdefault("priority", "high")
    migrated.setdefault("notes", [])
    return migrated


def _migrate_test_assertion_draft(item: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(item)
    migrated.setdefault("kind", "state")
    migrated.setdefault("scope", "test_case")
    migrated.setdefault("notes", [])
    return migrated


def _migrate_atomic_action_plan_draft(item: dict[str, Any]) -> dict[str, Any]:
    migrated = dict(item)
    return migrated


def _document_summary(document: RequirementDraft | RequirementDocument | dict | None) -> dict[str, Any]:
    if document is None:
        return {"present": False}
    payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else document if isinstance(document, dict) else {}
    if not isinstance(payload, dict):
        payload = {}
    return {
        "present": True,
        "schema_version": payload.get("schema_version"),
        "activity": bool(payload.get("activity")),
        "checkin": bool(payload.get("checkin")),
        "time": bool(payload.get("time")),
        "eligibility": bool(payload.get("eligibility")),
        "participation": bool(payload.get("participation")),
        "source_facts": len(payload.get("source_facts") or []),
        "derived_logic": len(payload.get("derived_logic") or []),
        "test_cases": len(payload.get("test_cases") or []),
        "atomic_action_plans": len(payload.get("atomic_action_plans") or []),
    }

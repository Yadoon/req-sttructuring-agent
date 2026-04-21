from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from api.coordinator import SharedContext
from api.conversation_structured import StructuredConversation
from structuring.protocol import ExtractionResult, PendingItem
from structuring.schema import RequirementDocument, RequirementDraft

PERSIST_VERSION = 1


def save_session_payload(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_to_jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def load_session_payload(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def session_to_payload(session_id: str, convo: StructuredConversation) -> dict[str, Any]:
    context = convo._coordinator.context
    return {
        "persist_version": PERSIST_VERSION,
        "session_id": session_id,
        "session_state": convo.state.value if hasattr(convo.state, "value") else str(convo.state),
        "session_round": convo.round,
        "context": _to_jsonable(context),
    }


def payload_to_context(payload: dict[str, Any]) -> SharedContext:
    context_payload = dict(payload.get("context") or {})
    document = context_payload.get("document")
    extraction = context_payload.get("extraction")
    pending_items = context_payload.get("pending_items") or []
    if isinstance(document, dict):
        document = _restore_document(document)
    if isinstance(extraction, dict):
        extraction = ExtractionResult.model_validate(extraction)
    pending_items = [PendingItem.model_validate(item) if isinstance(item, dict) else item for item in pending_items]
    return SharedContext(
        session_id=context_payload.get("session_id") or payload.get("session_id"),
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
    )


def restore_session(payload: dict[str, Any], engine, max_rounds: int = 100) -> StructuredConversation:
    from api.conversation_structured import StructuredConversation
    from api.coordinator import ConversationCoordinator

    convo = StructuredConversation(engine, max_rounds)
    convo._coordinator = ConversationCoordinator(getattr(engine, "_skills", None))
    convo._coordinator.context = payload_to_context(payload)
    return convo


def load_all_sessions(data_dir: Path, engine, max_rounds: int = 100) -> dict[str, StructuredConversation]:
    sessions: dict[str, StructuredConversation] = {}
    if not data_dir.exists():
        return sessions
    for path in data_dir.glob("*.json"):
        payload = load_session_payload(path)
        session_id = payload.get("session_id")
        if not session_id:
          continue
        sessions[session_id] = restore_session(payload, engine, max_rounds=max_rounds)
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
        return RequirementDraft.model_validate(payload)
    return RequirementDocument.model_validate(payload)

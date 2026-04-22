"""Shared context and coordinator for structured conversations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from loguru import logger
from pydantic import ValidationError

from api.errors import ConfirmationConflictError
from structuring.protocol import ConversationTurn, ExtractionResult, PendingItem, PendingItemStatus, PromptContext, RequirementDocument, RequirementDraft
from structuring.schema import materialize_requirement_document, requirement_confirmation_details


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
    latest_suggestion_id: str | None = None
    latest_suggestion: dict | None = None
    restored_from_legacy_draft: bool = False


class ConversationCoordinator:
    def __init__(self, skill_manager=None):
        self.context = SharedContext()
        self._skill_manager = skill_manager

    def record_user_input(self, user_input: str) -> None:
        self.context.round += 1
        self.context.last_user_input = user_input
        self.context.conversation_history.append({"role": "user", "content": user_input})

    def record_assistant_message(self, message: str) -> None:
        self.context.conversation_history.append({"role": "assistant", "content": message})

    def set_stage(self, stage: str) -> None:
        self.context.stage = stage

    def update_extraction(self, skill_name: str, document: RequirementDraft | RequirementDocument, extraction: ExtractionResult) -> None:
        logger.info(
            "Updating session context from extraction: session_id={} skill={} stage_before={} document_before={} document_after={} pending_items_after={}",
            self.context.session_id,
            skill_name,
            self.context.stage,
            self._document_summary(self.context.document),
            self._document_summary(document),
            len(extraction.pending_items),
        )
        self.context.skill_name = skill_name
        self.context.document = document
        self.context.extraction = extraction
        self.set_stage(extraction.status.value)
        self.context.pending_items = self._derive_pending_items(skill_name, document, extraction.pending_items)
        logger.info(
            "Session context updated: session_id={} stage_after={} document_now={} pending_items_now={}",
            self.context.session_id,
            self.context.stage,
            self._document_summary(self.context.document),
            len(self.context.pending_items),
        )

    def archive(self) -> None:
        self.context.archive_state = "archived"
        self.set_stage("archived")

    def close(self) -> None:
        self.context.archive_state = "closed"
        self.set_stage("closed")

    def confirm_requirement(self) -> None:
        details = requirement_confirmation_details(self.context.document)
        if details:
            canonical_details = [
                {
                    "path": self._canonicalize_pending_path(item.get("path", "document")),
                    "message": item.get("message", "document is not confirmable yet"),
                }
                for item in details
            ]
            self._apply_blocked_details(canonical_details, source="confirm_requirement")
            raise ConfirmationConflictError("document is not confirmable yet", details=canonical_details)

        self.context.archive_state = "requirement_confirmed"
        self.set_stage("confirm_requirement")
        self.context.pending_items = [
            PendingItem(
                path=item.path,
                status=PendingItemStatus.validated,
                reason=item.reason,
                priority=item.priority,
                source=item.source,
                blocking_by=item.blocking_by,
            )
            for item in self.context.pending_items
        ]

    def reopen_requirement(self) -> None:
        self.context.archive_state = "open"
        self.set_stage("draft_requirement")

    def confirm_test(self) -> None:
        if self.context.document is None:
            raise ConfirmationConflictError(
                "document is not confirmable yet",
                details=[{"path": "document", "message": "no document available to confirm"}],
            )
        placeholder_details = self._require_confirmable_test_case_fields(self.context.document)
        if placeholder_details:
            self._apply_blocked_details(placeholder_details, source="confirm_test")
            raise ConfirmationConflictError("document is not confirmable yet", details=placeholder_details)
        try:
            self.context.document = materialize_requirement_document(self.context.document)
        except ValidationError as e:
            details = format_validation_error_details(e.errors(), self._canonicalize_pending_path)
            self._apply_blocked_details(details, source="confirm_test")
            raise ConfirmationConflictError("document is not confirmable yet", details=details) from e

        self.context.archive_state = "test_confirmed"
        self.set_stage("confirm_test")
        self.context.pending_items = [
            PendingItem(
                path=item.path,
                status=PendingItemStatus.validated,
                reason=item.reason,
                priority=item.priority,
                source=item.source,
                blocking_by=item.blocking_by,
            )
            for item in self.context.pending_items
        ]

    def _require_confirmable_test_case_fields(self, document) -> list[dict]:
        if not hasattr(document, "model_dump"):
            return []
        payload = document.model_dump(exclude_none=True)
        test_cases = payload.get("test_cases")
        if not isinstance(test_cases, list):
            return []
        details: list[dict] = []
        for idx, case in enumerate(test_cases):
            if not isinstance(case, dict):
                continue
            if case.get("title") in {"Auto-filled test case", None, ""}:
                details.append({"path": f"test_cases[{idx}].title", "message": "title is required"})
            if case.get("test_level") in {"ui", None, ""}:
                details.append({"path": f"test_cases[{idx}].test_level", "message": "test_level is required"})
            if case.get("priority") in {"P1", None, ""}:
                details.append({"path": f"test_cases[{idx}].priority", "message": "priority is required"})
            if case.get("type") in {"positive", None, ""}:
                details.append({"path": f"test_cases[{idx}].type", "message": "type is required"})
            if case.get("expected") in {"Auto-filled expected result", None, ""}:
                details.append({"path": f"test_cases[{idx}].expected", "message": "expected is required"})
        return details

    def reopen_test(self) -> None:
        self.context.archive_state = "open"
        self.set_stage("draft_test")

    def next_state_for_extraction(self, extraction: ExtractionResult) -> str:
        if extraction.status.value == "invalid":
            return "invalid"
        if extraction.status.value == "complete":
            return "complete"
        return "need_more_info"

    def advance_for_extraction(self, extraction: ExtractionResult) -> str:
        stage = self.next_state_for_extraction(extraction)
        self.set_stage(stage)
        return stage

    def build_question_context(self, user_input: str) -> PromptContext:
        skill = self.context.skill_name or "unknown"
        return PromptContext(
            skill_name=skill,
            skill_spec={},
            current_document=self.context.document,
            pending_items=list(self.context.pending_items),
            conversation_history=[ConversationTurn(role="user", content=user_input)],
            similar_cases=self.context.similar_cases,
        )

    def conversation_phase(self) -> str:
        if self.context.stage == "start":
            return "initial"
        if self.context.stage in {"extracting", "need_more_info"}:
            return "refine"
        return "done"

    def turn_action(self) -> str:
        phase = self.conversation_phase()
        if phase == "initial":
            return "handle_first_input"
        if phase == "refine":
            return "handle_refine"
        return "done"

    def build_turn_context(self, user_input: str) -> PromptContext:
        return PromptContext(
            skill_name=self.context.skill_name or "unknown",
            skill_spec={},
            current_document=self.context.document,
            pending_items=list(self.context.pending_items),
            conversation_history=[ConversationTurn(role="user", content=user_input)],
            similar_cases=self.context.similar_cases,
        )

    @staticmethod
    def _document_summary(document) -> dict:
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

    def _canonicalize_pending_path(self, path: str) -> str:
        if not path:
            return path
        canonical = str(path)
        replacements = [
            ("SourceFacts[", "source_facts["),
            ("DerivedLogic[", "derived_logic["),
            ("TestCases[", "test_cases["),
            (".id", ".fact_id"),
            (".description", ".name"),
            (".scenario", ".title"),
            (".group", ".tags"),
        ]
        for source, target in replacements:
            canonical = canonical.replace(source, target)
        if canonical.startswith("derived_logic["):
            canonical = canonical.replace(".fact_id", ".logic_id")
        elif canonical.startswith("test_cases["):
            canonical = canonical.replace(".fact_id", ".case_id")
        return canonical

    def _apply_blocked_details(self, details: list[dict], *, source: str) -> None:
        self.context.pending_items = [
            PendingItem(
                path=item.get("path", "unknown"),
                status=PendingItemStatus.blocked,
                reason=item.get("message", "document is not confirmable yet"),
                priority="high",
                source=source,
                blocking_by=[],
            )
            for item in details
        ]

    def _derive_pending_items(
        self,
        skill_name: str,
        document: RequirementDraft | RequirementDocument | None,
        overlay_items: list[PendingItem] | list[dict] | None = None,
    ) -> list[PendingItem]:
        derived: list[PendingItem] = []
        overlay_by_path: dict[str, PendingItem] = {}
        for item in overlay_items or []:
            pending_item = self._to_pending_item(item)
            overlay_by_path[self._canonicalize_pending_path(pending_item.path)] = pending_item
        if self._skill_manager is not None and skill_name and hasattr(self._skill_manager, "get_pending_items"):
            if document is None:
                base = {}
            elif hasattr(document, "model_dump"):
                base = document.model_dump()
            else:
                base = dict(document)
            for field in self._skill_manager.get_pending_items(skill_name, base):
                pending_item = self._to_pending_item(field)
                canonical = self._canonicalize_pending_path(pending_item.path)
                derived.append(overlay_by_path.pop(canonical, pending_item))
        derived.extend(overlay_by_path.values())
        return self._dedupe_pending_items(derived)

    def _dedupe_pending_items(self, items: list[PendingItem]) -> list[PendingItem]:
        merged: dict[str, PendingItem] = {}
        for item in items:
            canonical = self._canonicalize_pending_path(item.path)
            existing = merged.get(canonical)
            if existing is None or self._pending_item_rank(item) >= self._pending_item_rank(existing):
                merged[canonical] = PendingItem(
                    path=canonical,
                    status=item.status,
                    reason=item.reason,
                    priority=item.priority,
                    source=item.source,
                    quality=item.quality,
                    details=item.details,
                    blocking_by=item.blocking_by,
                    current=item.current,
                    incoming=item.incoming,
                )
        return list(merged.values())

    def _pending_item_rank(self, item: PendingItem) -> int:
        quality_rank = {
            "conflicting": 3,
            "ambiguous": 2,
            "underspecified": 1,
            "clear": 0,
        }
        return quality_rank.get(item.quality.value if hasattr(item.quality, "value") else str(item.quality), 0)

    def _to_pending_item(self, item) -> PendingItem:
        if isinstance(item, PendingItem):
            details = list(item.details)
            if item.quality == "conflicting" and not details:
                detail = {}
                if item.current is not None:
                    detail["current"] = item.current
                if item.incoming is not None:
                    detail["incoming"] = item.incoming
                if item.reason:
                    detail["reason"] = item.reason
                if detail:
                    details = [detail]
            elif item.quality in {"ambiguous", "underspecified"} and not details:
                details = [item.reason]
            return PendingItem(
                path=self._canonicalize_pending_path(item.path),
                status=item.status,
                reason=item.reason,
                priority=item.priority,
                source=item.source,
                quality=item.quality,
                details=details,
                blocking_by=item.blocking_by,
                current=item.current,
                incoming=item.incoming,
            )
        if isinstance(item, dict):
            payload = dict(item)
            payload["path"] = self._canonicalize_pending_path(payload.get("path") or payload.get("field") or payload.get("name") or "unknown")
            payload.setdefault("status", "missing")
            payload.setdefault("priority", "medium")
            payload.setdefault("source", "extraction")
            payload.setdefault("quality", "clear")
            payload.setdefault("details", [])
            payload.setdefault("blocking_by", [])
            payload.setdefault("current", None)
            payload.setdefault("incoming", None)
            payload.setdefault("reason", payload.get("ask") or payload.get("suggested_question") or payload.get("pitfall") or "Missing required field")
            if payload["quality"] == "conflicting" and not payload["details"]:
                detail = {}
                if "current" in payload:
                    detail["current"] = payload["current"]
                if "incoming" in payload:
                    detail["incoming"] = payload["incoming"]
                if "reason" in payload:
                    detail["reason"] = payload["reason"]
                if detail:
                    payload["details"] = [detail]
            elif payload["quality"] in {"ambiguous", "underspecified"} and not payload["details"]:
                payload["details"] = [payload["reason"]]
            return PendingItem.model_validate(payload)
        return PendingItem.model_validate(
            {
                "path": self._canonicalize_pending_path(str(item)),
                "status": "missing",
                "reason": "Missing required field",
                "priority": "medium",
                "source": "extraction",
                "blocking_by": [],
            }
        )


def format_validation_error_details(
    errors: Iterable[dict],
    canonicalize_path,
) -> list[dict]:
    details = []
    for err in errors:
        raw_path = _loc_to_path(err.get("loc", ()))
        details.append({"path": canonicalize_path(raw_path), "message": err["msg"]})
    return details


def _loc_to_path(loc) -> str:
    parts: list[str] = []
    for item in loc:
        if isinstance(item, int):
            if parts:
                parts[-1] = f"{parts[-1]}[{item}]"
            else:
                parts.append(f"[{item}]")
        else:
            parts.append(str(item))
    return ".".join(parts)


__all__ = ["ConversationCoordinator", "SharedContext", "format_validation_error_details"]

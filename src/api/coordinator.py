"""Shared context and coordinator for structured conversations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from pydantic import ValidationError

from api.errors import ConfirmationConflictError
from structuring.protocol import ConversationTurn, ExtractionResult, PendingItem, PendingItemStatus, PromptContext, QuestionPlan, RequirementDocument, RequirementDraft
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
    missing_fields: list[dict] = field(default_factory=list)
    question_plan: QuestionPlan | None = None
    asked_questions: list[str] = field(default_factory=list)
    conversation_history: list[dict] = field(default_factory=list)
    archive_state: str = "open"
    round: int = 0
    last_user_input: str | None = None
    similar_cases: list[dict] = field(default_factory=list)


class ConversationCoordinator:
    def __init__(self):
        self.context = SharedContext()

    def record_user_input(self, user_input: str) -> None:
        self.context.round += 1
        self.context.last_user_input = user_input
        self.context.conversation_history.append({"role": "user", "content": user_input})

    def record_assistant_message(self, message: str) -> None:
        self.context.conversation_history.append({"role": "assistant", "content": message})

    def set_stage(self, stage: str) -> None:
        self.context.stage = stage

    def update_extraction(self, skill_name: str, document: RequirementDraft | RequirementDocument, extraction: ExtractionResult) -> None:
        self.context.skill_name = skill_name
        self.context.document = document
        self.context.extraction = extraction
        self.set_stage(extraction.status.value)
        pending = [
            PendingItem(
                path=self._canonicalize_pending_path(field.path),
                status=PendingItemStatus.missing,
                reason=field.reason,
                priority=field.priority,
                source="extraction",
                blocking_by=[],
            )
            for field in extraction.missing_fields
        ]
        self.context.pending_items = pending
        self.context.missing_fields = [self._to_missing_field(item) for item in pending]

    def update_question_plan(self, plan: QuestionPlan | None) -> None:
        self.context.question_plan = plan
        if plan is not None:
            pending = [
                PendingItem(
                    path=self._canonicalize_pending_path(field.path),
                    status=PendingItemStatus.missing,
                    reason=field.reason,
                    priority=field.priority,
                    source="question_plan",
                    blocking_by=[],
                )
                for field in plan.missing_fields
            ]
            self.context.pending_items = pending
            self.context.missing_fields = [self._to_missing_field(item) for item in pending]

    def remember_questions(self, questions: list[str]) -> None:
        for question in questions:
            if question not in self.context.asked_questions:
                self.context.asked_questions.append(question)

    def dedupe_questions(self, questions: list[dict]) -> list[dict]:
        deduped = []
        seen = set(self.context.asked_questions)
        for question in questions:
            text = question.get("question", "")
            if not text or text in seen:
                continue
            seen.add(text)
            deduped.append(question)
        return deduped

    def archive(self) -> None:
        self.context.archive_state = "archived"
        self.set_stage("archived")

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
            raise ConfirmationConflictError(
                "document is not confirmable yet",
                details=canonical_details,
            )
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
        self.context.missing_fields = [self._to_missing_field(item) for item in self.context.pending_items]

    def reopen_requirement(self) -> None:
        self.context.archive_state = "open"
        self.set_stage("draft_requirement")

    def confirm_test(self) -> None:
        if self.context.document is None:
            raise ConfirmationConflictError(
                "document is not confirmable yet",
                details=[{"path": "document", "message": "no document available to confirm"}],
            )
        try:
            self.context.document = materialize_requirement_document(self.context.document)
        except ValidationError as e:
            details = format_validation_error_details(e.errors(), self._canonicalize_pending_path)
            self._apply_blocked_details(details, source="confirm_test")
            raise ConfirmationConflictError(
                "document is not confirmable yet",
                details=details,
            ) from e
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
        self.context.missing_fields = [self._to_missing_field(item) for item in self.context.pending_items]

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
            missing_fields=[
                self._to_missing_field(field)
                for field in self.context.pending_items or self.context.missing_fields
            ],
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
            missing_fields=[
                self._to_missing_field(field)
                for field in self.context.pending_items or self.context.missing_fields
            ],
            conversation_history=[ConversationTurn(role="user", content=user_input)],
            similar_cases=self.context.similar_cases,
        )

    def _to_missing_field(self, item) -> dict:
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        return {
            "path": item.get("path", "unknown"),
            "reason": item.get("reason", "Missing required field"),
            "priority": item.get("priority", "medium"),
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

        canonical = canonical.replace("source_facts[", "source_facts[")
        canonical = canonical.replace("derived_logic[", "derived_logic[")
        canonical = canonical.replace("test_cases[", "test_cases[")

        if canonical.startswith("derived_logic["):
            canonical = canonical.replace(".fact_id", ".logic_id")
        elif canonical.startswith("test_cases["):
            canonical = canonical.replace(".fact_id", ".case_id")

        return canonical

    def _apply_blocked_details(self, details: list[dict], *, source: str) -> None:
        pending = [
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
        self.context.pending_items = pending
        self.context.missing_fields = [self._to_missing_field(item) for item in pending]


def format_validation_error_details(
    errors: Iterable[dict],
    canonicalize_path,
) -> list[dict]:
    details = []
    for err in errors:
        raw_path = _loc_to_path(err.get("loc", ()))
        details.append(
            {
                "path": canonicalize_path(raw_path),
                "message": err["msg"],
            }
        )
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

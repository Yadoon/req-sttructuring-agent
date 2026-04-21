"""Structured conversation flow built on top of structured requirement models."""

from __future__ import annotations

from enum import Enum

from loguru import logger

from api.coordinator import ConversationCoordinator
from structuring.protocol import ExtractionResult


class StructuredConversationState(Enum):
    START = "start"
    DRAFT_REQUIREMENT = "draft_requirement"
    CONFIRM_REQUIREMENT = "confirm_requirement"
    DRAFT_TEST = "draft_test"
    CONFIRM_TEST = "confirm_test"
    ARCHIVED = "archived"
    CLOSED = "closed"
    EXTRACTING = "extracting"
    NEED_MORE_INFO = "need_more_info"
    COMPLETE = "complete"
    INVALID = "invalid"


class StructuredConversation:
    def __init__(self, engine, max_rounds: int = 100):
        self._engine = engine
        self._max_rounds = max_rounds
        self._coordinator = ConversationCoordinator(getattr(engine, "_skills", None))

    @property
    def state(self) -> StructuredConversationState:
        return StructuredConversationState(self._coordinator.context.stage)

    @property
    def round(self) -> int:
        return self._coordinator.context.round

    @property
    def document(self):
        return self._coordinator.context.document

    @property
    def extraction(self):
        return self._coordinator.context.extraction

    @property
    def llm_raw_response(self) -> str | None:
        extraction = self._coordinator.context.extraction
        return extraction.raw_response if extraction is not None else None

    @property
    def llm_parse_error(self) -> str | None:
        extraction = self._coordinator.context.extraction
        return extraction.parse_error if extraction is not None else None

    def handle_input(self, user_input: str) -> dict:
        self._coordinator.record_user_input(user_input)
        logger.info(f"structured conversation round={self.round} state={self.state.value}")

        action = self._coordinator.turn_action()
        handlers = {
            "handle_first_input": self._handle_first_input,
            "handle_refine": self._handle_refine,
        }
        handler = handlers.get(action)
        if handler is not None:
            return handler(user_input)
        return self._build_response("current session is complete", StructuredConversationState.COMPLETE)

    def _handle_first_input(self, user_input: str) -> dict:
        document, skill_name, extraction = self._engine.process_structured(user_input)

        self._coordinator.update_extraction(skill_name, document, extraction)

        next_state = self._coordinator.advance_for_extraction(extraction)

        if next_state == "invalid":
            return self._build_response(
                self._format_invalid_message(extraction),
                StructuredConversationState.INVALID,
                document=document,
                extraction=extraction,
            )

        if next_state == "complete":
            return self._build_response(
                "structured extraction complete",
                StructuredConversationState.COMPLETE,
                document=document,
                extraction=extraction,
            )

        message = self._format_pending_items_message(self._coordinator.context.pending_items)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=document,
            extraction=extraction,
        )

    def _handle_refine(self, user_input: str) -> dict:
        if self.round > self._max_rounds:
            self._coordinator.set_stage(StructuredConversationState.COMPLETE.value)
            return self._build_response(
                "max rounds reached, closing this session",
                StructuredConversationState.COMPLETE,
                document=self.document,
            )

        extraction_state = self._coordinator.context.extraction
        skill_name = self._coordinator.context.skill_name
        if extraction_state is None:
            document, skill_name, extraction = self._engine.process_structured(user_input)
            self._coordinator.update_extraction(skill_name, document, extraction)
            next_state = self._coordinator.advance_for_extraction(extraction)
            if next_state == "complete":
                return self._build_response(
                    "structured extraction complete",
                    StructuredConversationState.COMPLETE,
                    document=document,
                    extraction=extraction,
                )
            if next_state == "invalid":
                return self._build_response(
                    self._format_invalid_message(extraction),
                    StructuredConversationState.INVALID,
                    document=document,
                    extraction=extraction,
                )
            message = self._format_pending_items_message(self._coordinator.context.pending_items)
            return self._build_response(
                message,
                StructuredConversationState.NEED_MORE_INFO,
                document=document,
                extraction=extraction,
            )

        extraction = self._engine.refine_structured(user_input, skill_name, extraction_state)
        self._coordinator.update_extraction(skill_name, extraction.document, extraction)

        next_state = self._coordinator.advance_for_extraction(extraction)

        if next_state == "invalid":
            return self._build_response(
                self._format_invalid_message(extraction),
                StructuredConversationState.INVALID,
                document=extraction.document,
                extraction=extraction,
            )

        if next_state == "complete":
            return self._build_response(
                "structured extraction complete",
                StructuredConversationState.COMPLETE,
                document=extraction.document,
                extraction=extraction,
            )

        message = self._format_pending_items_message(self._coordinator.context.pending_items)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=extraction.document,
            extraction=extraction,
        )
    def _format_pending_items_message(self, pending_items) -> str:
        pending_items = [item for item in pending_items if self._pending_item_quality(item) != "clear"]
        if not pending_items:
            return "structured extraction complete"
        lines = ["The current request still needs the following details:"]
        for idx, item in enumerate(pending_items[:3], 1):
            lines.append(f"{idx}. {item.path} - {item.reason}")
        return "\n".join(lines)

    def _pending_item_quality(self, item) -> str:
        quality = getattr(item, "quality", None)
        return quality.value if hasattr(quality, "value") else str(quality or "clear")

    def _build_response(
        self,
        message: str,
        state: StructuredConversationState,
        document=None,
        extraction: ExtractionResult | None = None,
    ) -> dict:
        self._coordinator.record_assistant_message(message)
        return {
            "state": state,
            "message": message,
            "document": document or self.document,
            "extraction": extraction or self.extraction,
            "pending_items": list(self._coordinator.context.pending_items),
            "similar_cases": self._coordinator.context.similar_cases,
        }

    def _format_invalid_message(self, extraction: ExtractionResult) -> str:
        parts = ["model output could not be parsed into valid JSON"]
        if extraction.parse_error:
            parts.append(f"parse error: {extraction.parse_error}")
        return "\n".join(parts)


__all__ = ["StructuredConversation", "StructuredConversationState"]

"""Structured conversation flow built on top of structured requirement models."""

from __future__ import annotations

from enum import Enum

from loguru import logger

from api.coordinator import ConversationCoordinator
from structuring.agents import QuestionerAgent
from structuring.protocol import ExtractionResult, QuestionPlan


class StructuredConversationState(Enum):
    START = "start"
    DRAFT_REQUIREMENT = "draft_requirement"
    CONFIRM_REQUIREMENT = "confirm_requirement"
    DRAFT_TEST = "draft_test"
    CONFIRM_TEST = "confirm_test"
    ARCHIVED = "archived"
    EXTRACTING = "extracting"
    NEED_MORE_INFO = "need_more_info"
    COMPLETE = "complete"
    INVALID = "invalid"


class StructuredConversation:
    def __init__(self, engine, max_rounds: int = 5):
        self._engine = engine
        self._max_rounds = max_rounds
        self._questioner = QuestionerAgent(engine._ai) if hasattr(engine, "_ai") else None
        self._coordinator = ConversationCoordinator()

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
    def question_plan(self):
        return self._coordinator.context.question_plan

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

        plan = self._build_question_plan(extraction)
        self._coordinator.update_question_plan(plan)
        message = self._format_questions(plan)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=document,
            extraction=extraction,
            question_plan=plan,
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
            plan = self._build_question_plan(extraction)
            self._coordinator.update_question_plan(plan)
            message = self._format_questions(plan)
            return self._build_response(
                message,
                StructuredConversationState.NEED_MORE_INFO,
                document=document,
                extraction=extraction,
                question_plan=plan,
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

        plan = self._build_question_plan(extraction)
        self._coordinator.update_question_plan(plan)
        message = self._format_questions(plan)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=extraction.document,
            extraction=extraction,
            question_plan=plan,
        )

    def _build_question_plan(self, extraction: ExtractionResult) -> QuestionPlan | None:
        missing = extraction.missing_fields
        if not missing:
            return None

        plan_context = self._coordinator.build_turn_context(self._coordinator.context.last_user_input or "")
        if self._questioner is not None:
            plan = self._questioner.plan(plan_context)
            filtered = self._coordinator.dedupe_questions([q.model_dump() for q in plan.questions])
            if len(filtered) != len(plan.questions):
                plan = QuestionPlan.model_validate({**plan.model_dump(), "questions": filtered})
            self._coordinator.remember_questions([q["question"] for q in filtered])
            return plan

        questions = [
            {
                "field": field.path,
                "question": f"Please provide details for {field.path}",
                "reason": field.reason,
                "priority": field.priority.value,
            }
            for field in missing[:3]
        ]
        questions = self._coordinator.dedupe_questions(questions)
        self._coordinator.remember_questions([q["question"] for q in questions])
        return QuestionPlan.model_validate(
            {
                "status": "need_more_info",
                "missing_fields": [field.model_dump() for field in missing],
                "questions": questions,
            }
        )

    def _format_questions(self, plan: QuestionPlan | None) -> str:
        if not plan or not plan.questions:
            return "structured extraction complete"
        lines = ["The current request still needs the following details:"]
        for idx, q in enumerate(plan.questions, 1):
            lines.append(f"{idx}. {q.question}")
        return "\n".join(lines)

    def _build_response(
        self,
        message: str,
        state: StructuredConversationState,
        document=None,
        extraction: ExtractionResult | None = None,
        question_plan: QuestionPlan | None = None,
    ) -> dict:
        self._coordinator.record_assistant_message(message)
        return {
            "state": state,
            "message": message,
            "document": document or self.document,
            "extraction": extraction or self.extraction,
            "question_plan": question_plan or self.question_plan,
            "similar_cases": self._coordinator.context.similar_cases,
        }

    def _format_invalid_message(self, extraction: ExtractionResult) -> str:
        parts = ["model output could not be parsed into valid JSON"]
        if extraction.parse_error:
            parts.append(f"parse error: {extraction.parse_error}")
        return "\n".join(parts)


__all__ = ["StructuredConversation", "StructuredConversationState"]

"""Structured conversation flow built on top of structured requirement models."""

from __future__ import annotations

from enum import Enum

from loguru import logger

from structuring.prompt import build_question_plan_tool_spec
from structuring.protocol import ExtractionResult, QuestionPlan, RequirementDocument


class StructuredConversationState(Enum):
    START = "start"
    EXTRACTING = "extracting"
    NEED_MORE_INFO = "need_more_info"
    COMPLETE = "complete"
    INVALID = "invalid"
    NO_SKILL_MATCH = "no_skill_match"


class StructuredConversation:
    def __init__(self, engine, max_rounds: int = 5):
        self._engine = engine
        self._max_rounds = max_rounds
        self._build_question_plan = self._build_question_plan_tool
        self._state = StructuredConversationState.START
        self._round = 0
        self._skill_name: str | None = None
        self._document: RequirementDocument | None = None
        self._extraction: ExtractionResult | None = None
        self._question_plan: QuestionPlan | None = None
        self._history: list[dict] = []
        self._similar_cases: list[dict] = []

    @property
    def state(self) -> StructuredConversationState:
        return self._state

    @property
    def round(self) -> int:
        return self._round

    @property
    def document(self) -> RequirementDocument | None:
        return self._document

    @property
    def extraction(self) -> ExtractionResult | None:
        return self._extraction

    @property
    def question_plan(self) -> QuestionPlan | None:
        return self._question_plan

    @property
    def llm_raw_response(self) -> str | None:
        if self._extraction is None:
            return None
        return self._extraction.raw_response

    @property
    def llm_parse_error(self) -> str | None:
        if self._extraction is None:
            return None
        return self._extraction.parse_error

    def handle_input(self, user_input: str) -> dict:
        self._round += 1
        self._history.append({"role": "user", "content": user_input})
        logger.info(f"structured conversation round={self._round} state={self._state.value}")

        if self._state in (StructuredConversationState.START, StructuredConversationState.NO_SKILL_MATCH):
            return self._handle_first_input(user_input)
        if self._state in (StructuredConversationState.EXTRACTING, StructuredConversationState.NEED_MORE_INFO):
            return self._handle_refine(user_input)
        return self._build_response("当前已完成，无需继续补充", StructuredConversationState.COMPLETE)

    def _handle_first_input(self, user_input: str) -> dict:
        try:
            document, skill_name, extraction = self._engine.process_structured(user_input)
        except ValueError:
            self._state = StructuredConversationState.NO_SKILL_MATCH
            return self._build_response("未识别到可匹配的 skill，请再补充一些业务细节", StructuredConversationState.NO_SKILL_MATCH)

        self._document = document
        self._skill_name = skill_name
        self._extraction = extraction

        if extraction.status.value == "invalid":
            self._state = StructuredConversationState.INVALID
            return self._build_response(
                self._format_invalid_message(extraction),
                StructuredConversationState.INVALID,
                document=document,
                extraction=extraction,
            )

        if extraction.status.value == "complete":
            self._state = StructuredConversationState.COMPLETE
            return self._build_response(
                "结构化抽取完成",
                StructuredConversationState.COMPLETE,
                document=document,
                extraction=extraction,
            )

        self._state = StructuredConversationState.NEED_MORE_INFO
        self._question_plan = self._build_question_plan(extraction)
        message = self._format_questions(self._question_plan)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=document,
            extraction=extraction,
            question_plan=self._question_plan,
        )

    def _handle_refine(self, user_input: str) -> dict:
        if self._round > self._max_rounds:
            self._state = StructuredConversationState.COMPLETE
            return self._build_response(
                "已达到最大轮次，先结束本轮补问",
                StructuredConversationState.COMPLETE,
                document=self._document,
            )

        if not self._skill_name or self._extraction is None:
            self._state = StructuredConversationState.NO_SKILL_MATCH
            return self._build_response(
                "当前没有可继续补全的 skill 上下文，请重新开始",
                StructuredConversationState.NO_SKILL_MATCH,
            )

        extraction = self._engine.refine_structured(user_input, self._skill_name, self._extraction.raw_fields)
        self._extraction = extraction
        self._document = extraction.document

        if extraction.status.value == "invalid":
            self._state = StructuredConversationState.INVALID
            return self._build_response(
                self._format_invalid_message(extraction),
                StructuredConversationState.INVALID,
                document=extraction.document,
                extraction=extraction,
            )

        if extraction.status.value == "complete":
            self._state = StructuredConversationState.COMPLETE
            return self._build_response(
                "结构化抽取完成",
                StructuredConversationState.COMPLETE,
                document=extraction.document,
                extraction=extraction,
            )

        self._state = StructuredConversationState.NEED_MORE_INFO
        self._question_plan = self._build_question_plan(extraction)
        message = self._format_questions(self._question_plan)
        return self._build_response(
            message,
            StructuredConversationState.NEED_MORE_INFO,
            document=extraction.document,
            extraction=extraction,
            question_plan=self._question_plan,
        )

    def _build_question_plan(self, extraction: ExtractionResult) -> QuestionPlan | None:
        missing = extraction.missing_fields
        if not missing:
            return None
        questions = []
        for field in missing[:3]:
            questions.append(
                {
                    "field": field.path,
                    "question": f"请补充 {field.path} 的具体内容",
                    "reason": field.reason,
                    "priority": field.priority.value,
                }
            )
        return QuestionPlan.model_validate(
            {
                "status": "need_more_info",
                "missing_fields": [field.model_dump() for field in missing],
                "questions": questions,
            }
        )

    def _format_questions(self, plan: QuestionPlan | None) -> str:
        if not plan or not plan.questions:
            return "结构化抽取完成"
        lines = ["当前还需要补充以下信息："]
        for idx, q in enumerate(plan.questions, 1):
            lines.append(f"{idx}. {q.question}")
        return "\n".join(lines)

    def _build_response(
        self,
        message: str,
        state: StructuredConversationState,
        document: RequirementDocument | None = None,
        extraction: ExtractionResult | None = None,
        question_plan: QuestionPlan | None = None,
    ) -> dict:
        self._history.append({"role": "assistant", "content": message})
        return {
            "state": state,
            "message": message,
            "document": document or self._document,
            "extraction": extraction or self._extraction,
            "question_plan": question_plan or self._question_plan,
            "similar_cases": self._similar_cases,
        }

    def _format_invalid_message(self, extraction: ExtractionResult) -> str:
        parts = ["模型输出未解析成有效 JSON，已保留原始响应供排查。"]
        if extraction.parse_error:
            parts.append(f"解析错误：{extraction.parse_error}")
        return "\n".join(parts)


    def _build_question_plan_tool(self, extraction: ExtractionResult) -> QuestionPlan | None:
        missing = extraction.missing_fields
        if not missing:
            return None

        planned_questions = []
        for field in missing[:3]:
            planned_questions.append(
                {
                    "field": field.path,
                    "question": f"请补充 {field.path} 的具体内容",
                    "reason": field.reason,
                    "priority": field.priority.value,
                }
            )

        payload = {
            "status": "need_more_info",
            "missing_fields": [field.model_dump() for field in missing],
            "questions": planned_questions,
        }
        tool_spec = build_question_plan_tool_spec()
        if hasattr(self._engine._ai, "chat_with_tool"):
            trace = self._engine._ai.chat_with_tool(
                [
                    {"role": "system", "content": "Generate question plan JSON from missing fields."},
                    {"role": "user", "content": str(payload)},
                ],
                tool_name=tool_spec["name"],
                tool_description=tool_spec["description"],
                tool_parameters=tool_spec["parameters"],
            )
            if isinstance(trace.parsed, dict):
                payload = trace.parsed
        return QuestionPlan.model_validate(payload)


__all__ = ["StructuredConversation", "StructuredConversationState"]

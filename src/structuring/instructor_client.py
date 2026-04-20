"""Instructor-backed structured output helpers."""

from __future__ import annotations

from structuring.prompt import build_extraction_prompt, build_question_plan_prompt
from structuring.protocol import ExtractionResult, PromptContext, QuestionPlan

try:
    from instructor import from_openai
except ImportError:  # pragma: no cover - optional dependency
    from_openai = None


class InstructorStructuredClient:
    def __init__(self, ai_client=None, model: str = "unknown", instructor_client=None, max_tokens: int = 2048):
        if instructor_client is not None:
            self._client = instructor_client
        else:
            if from_openai is None:
                raise RuntimeError("Instructor dependency is not installed")
            self._client = from_openai(ai_client)
        self._model = model
        self._max_tokens = max_tokens

    def extract(self, context: PromptContext) -> ExtractionResult:
        messages = self._compact_extraction_messages(context)
        return self._client.chat.completions.create(
            model=self._model,
            response_model=ExtractionResult,
            messages=messages,
            max_tokens=self._max_tokens,
        )

    def plan(self, context: PromptContext) -> QuestionPlan:
        messages = self._compact_question_messages(context)
        return self._client.chat.completions.create(
            model=self._model,
            response_model=QuestionPlan,
            messages=messages,
            max_tokens=self._max_tokens,
        )

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    def _compact_extraction_messages(self, context: PromptContext) -> list[dict]:
        latest_user = self._latest_user_input(context)
        history_excerpt = self._compact_history(context)
        system = (
            "You are a structured requirement extractor.\n"
            "Only return information directly relevant to the current requirement.\n"
            "Do not fill in missing details.\n"
            "You must output a complete result that conforms to the schema.\n"
        )
        user = (
            f"skill: {context.skill_name}\n"
            f"current_document: {context.current_document.model_dump() if context.current_document else None}\n"
            f"pending_items: {[m.model_dump() for m in context.pending_items]}\n"
            f"recent_history: {history_excerpt}\n"
            f"current_input: {latest_user}"
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _compact_question_messages(self, context: PromptContext) -> list[dict]:
        latest_user = self._latest_user_input(context)
        system = (
            "You are a structured pending-items planner.\n"
            "Return the current pending items only.\n"
            "Do not invent new fields or free-form question text.\n"
        )
        user = (
            f"skill: {context.skill_name}\n"
            f"current_document: {context.current_document.model_dump() if context.current_document else None}\n"
            f"pending_items: {[m.model_dump() for m in context.pending_items]}\n"
            f"current_input: {latest_user}"
        )
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _compact_history(self, context: PromptContext) -> list[dict]:
        return [turn.model_dump() for turn in context.conversation_history[-2:]]

    def _latest_user_input(self, context: PromptContext) -> str:
        for turn in reversed(context.conversation_history):
            if turn.role == "user":
                return turn.content
        return ""


__all__ = ["InstructorStructuredClient"]

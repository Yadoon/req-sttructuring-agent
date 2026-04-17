"""Agent wrappers for structured requirement workflow."""

from __future__ import annotations

from structuring.prompt import (
    build_extraction_prompt,
    build_extraction_tool_spec,
    build_question_plan_prompt,
    build_question_plan_tool_spec,
)
from structuring.protocol import ExtractionResult, PromptContext, QuestionPlan


class ExtractorAgent:
    """Structured extraction agent.

    It only extracts structured requirement data and returns an ExtractionResult.
    """

    def __init__(self, ai_client):
        self._ai = ai_client

    def extract(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        messages = build_extraction_prompt(context)
        trace = self._extract_trace(messages)
        normalized = self._normalize_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        result = ExtractionResult.model_validate(normalized)
        return result, normalized.get("raw_fields", {})

    def _extract_trace(self, messages: list[dict]):
        if not hasattr(self._ai, "chat_with_tool"):
            raise RuntimeError("ExtractorAgent requires chat_with_tool support")
        tool_spec = build_extraction_tool_spec()
        return self._ai.chat_with_tool(
            messages,
            tool_name=tool_spec["name"],
            tool_description=tool_spec["description"],
            tool_parameters=tool_spec["parameters"],
        )

    def _normalize_payload(
        self,
        context: PromptContext,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
    ) -> dict:
        from structuring import StructuringEngine

        engine = object.__new__(StructuringEngine)
        return engine._normalize_extraction_payload(
            context,
            payload,
            raw_response=raw_response,
            parse_error=parse_error,
        )


class QuestionerAgent:
    """Structured question planning agent."""

    def __init__(self, ai_client):
        self._ai = ai_client

    def plan(self, context: PromptContext) -> QuestionPlan:
        messages = build_question_plan_prompt(context)
        trace = self._plan_trace(messages)
        payload = trace.parsed if isinstance(trace.parsed, dict) else {}
        return QuestionPlan.model_validate(payload)

    def _plan_trace(self, messages: list[dict]):
        if not hasattr(self._ai, "chat_with_tool"):
            raise RuntimeError("QuestionerAgent requires chat_with_tool support")
        tool_spec = build_question_plan_tool_spec()
        return self._ai.chat_with_tool(
            messages,
            tool_name=tool_spec["name"],
            tool_description=tool_spec["description"],
            tool_parameters=tool_spec["parameters"],
        )


__all__ = ["ExtractorAgent", "QuestionerAgent"]

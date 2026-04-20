"""Agent wrappers for structured requirement workflow."""

from __future__ import annotations

from loguru import logger

from structuring.prompt import (
    build_atomic_action_plan_prompt,
    build_atomic_action_plan_tool_spec,
    build_extraction_prompt,
    build_extraction_tool_spec,
    build_requirement_patch_prompt,
    build_requirement_patch_tool_spec,
)
from structuring.protocol import ExtractionResult, PendingItemQuality, PendingItemStatus, PromptContext
from structuring.schema import AtomicActionPlanDraft


class ExtractorAgent:
    """Structured extraction agent.

    It only extracts structured requirement data and returns an ExtractionResult.
    """

    def __init__(self, ai_client):
        self._ai = ai_client

    def extract(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        logger.info(
            "Planner call: extractor "
            f"skill={context.skill_name} current_document={'yes' if context.current_document else 'no'} "
            f"pending_items={len(context.pending_items)}"
        )
        if context.current_document is not None:
            return self.refine(context)
        messages = build_extraction_prompt(context)
        trace = self._extract_trace(messages)
        normalized = self._normalize_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        normalized = self._ensure_pending_items_or_retry(context, messages, normalized)
        result = ExtractionResult.model_validate(normalized)
        return result, normalized.get("raw_fields", {})

    def refine(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        if context.current_document is None:
            return self.extract(context)
        messages = build_requirement_patch_prompt(
            self._latest_user_input(context),
            {"skill": context.skill_name, **context.skill_spec},
            context.current_document.model_dump(),
            [item.model_dump() for item in context.pending_items],
        )
        trace = self._extract_patch_trace(messages)
        normalized = self._normalize_patch_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        normalized = self._ensure_patch_pending_items_or_retry(context, messages, normalized)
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

    def _extract_patch_trace(self, messages: list[dict]):
        if not hasattr(self._ai, "chat_with_tool"):
            raise RuntimeError("ExtractorAgent requires chat_with_tool support")
        tool_spec = build_requirement_patch_tool_spec()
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

    def _normalize_patch_payload(
        self,
        context: PromptContext,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
    ) -> dict:
        from structuring import StructuringEngine

        engine = object.__new__(StructuringEngine)
        return engine._normalize_patch_payload(
            context,
            payload,
            raw_response=raw_response,
            parse_error=parse_error,
        )

    def _ensure_pending_items_or_retry(
        self,
        context: PromptContext,
        messages: list[dict],
        normalized: dict,
    ) -> dict:
        if normalized.get("status") != "need_more_info":
            return normalized

        pending_items = normalized.get("pending_items") or []
        if pending_items:
            return normalized

        synthesized = self._pending_items_from_notes(normalized.get("notes", []))
        if synthesized:
            normalized["pending_items"] = synthesized
            return normalized

        retry_messages = [
            *messages,
            {
                "role": "system",
                "content": (
                    "The previous tool output was incomplete. "
                    "If the result is need_more_info, you must return a non-empty pending_items array. "
                    "Each pending item must include path, status, reason, priority, source, quality, details, and blocking_by."
                ),
            },
        ]
        trace = self._extract_trace(retry_messages)
        retried = self._normalize_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        if retried.get("status") == "need_more_info" and not retried.get("pending_items"):
            retried["pending_items"] = self._pending_items_from_notes(retried.get("notes", []))
        return retried

    def _ensure_patch_pending_items_or_retry(
        self,
        context: PromptContext,
        messages: list[dict],
        normalized: dict,
    ) -> dict:
        if normalized.get("pending_items"):
            return normalized
        synthesized = self._pending_items_from_notes(normalized.get("notes", []))
        if synthesized:
            normalized["pending_items"] = synthesized
            return normalized
        retry_messages = [
            *messages,
            {
                "role": "system",
                "content": (
                    "The previous tool output was incomplete. "
                    "If the result contains a document_patch, you must still return a non-empty pending_items array. "
                    "Each pending item must include path, status, reason, priority, source, quality, details, and blocking_by."
                ),
            },
        ]
        trace = self._extract_patch_trace(retry_messages)
        retried = self._normalize_patch_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        if not retried.get("pending_items"):
            retried["pending_items"] = self._pending_items_from_notes(retried.get("notes", []))
        return retried

    def _pending_items_from_notes(self, notes: list[str]) -> list[dict]:
        pending_items = []
        for idx, note in enumerate(notes, 1):
            text = str(note).strip()
            if not text:
                continue
            pending_items.append(
                {
                    "path": f"notes[{idx}]",
                    "status": PendingItemStatus.missing.value,
                    "reason": text,
                    "priority": "high" if idx == 1 else "medium",
                    "source": "notes",
                    "quality": PendingItemQuality.underspecified.value,
                    "details": [text],
                    "blocking_by": [],
                }
            )
        return pending_items

    def _latest_user_input(self, context: PromptContext) -> str:
        for turn in reversed(context.conversation_history):
            if turn.role == "user":
                return turn.content
        return ""


class AtomicActionPlannerAgent:
    """Structured execution-path planning agent."""

    def __init__(self, ai_client):
        self._ai = ai_client

    def plan(self, context: PromptContext, test_case: dict) -> AtomicActionPlanDraft:
        if test_case is None:
            raise ValueError("test_case is required for atomic action planning")
        logger.info(
            "Planner call: atomic_action_plan "
            f"skill={context.skill_name} test_case_id={test_case.get('case_id')} "
            f"test_case_title={test_case.get('title')} pending_items={len(context.pending_items)} "
            f"current_document={'yes' if context.current_document else 'no'}"
        )
        messages = build_atomic_action_plan_prompt(context, test_case=test_case)
        trace = self._plan_trace(messages)
        payload = trace.parsed if isinstance(trace.parsed, dict) else {}
        plan = AtomicActionPlanDraft.model_validate(payload)
        case_id = test_case.get("case_id")
        case_title = test_case.get("title")
        if case_id and plan.case_id not in {None, case_id}:
            raise ValueError(f"AtomicActionPlanDraft.case_id mismatch: expected {case_id}, got {plan.case_id}")
        if case_id and plan.case_id is None:
            plan = AtomicActionPlanDraft.model_validate({**plan.model_dump(), "case_id": case_id})
        if case_title and plan.title != case_title and plan.title != f"{case_title} execution path":
            raise ValueError(f"AtomicActionPlanDraft.title mismatch: expected {case_title} or {case_title} execution path, got {plan.title}")
        return plan

    def _plan_trace(self, messages: list[dict]):
        if not hasattr(self._ai, "chat_with_tool"):
            raise RuntimeError("AtomicActionPlannerAgent requires chat_with_tool support")
        tool_spec = build_atomic_action_plan_tool_spec()
        return self._ai.chat_with_tool(
            messages,
            tool_name=tool_spec["name"],
            tool_description=tool_spec["description"],
            tool_parameters=tool_spec["parameters"],
        )


__all__ = ["AtomicActionPlannerAgent", "ExtractorAgent"]

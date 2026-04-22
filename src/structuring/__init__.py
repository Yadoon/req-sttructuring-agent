"""Structured requirement orchestration."""

from __future__ import annotations

import re
import json
from datetime import datetime, timezone
from typing import get_args, get_origin
from uuid import uuid4

from loguru import logger
from pydantic import BaseModel, ValidationError

from structuring.agents import AtomicActionPlannerAgent, ExtractorAgent
from structuring.llm_client import LLMJSONTrace
from structuring.prompt import (
    build_backfill_test_cases_prompt,
    build_backfill_test_cases_tool_spec,
    build_extraction_prompt,
    build_refine_prompt,
    build_suggestion_tool_spec,
    build_suggestion_prompt,
    build_validation_prompt,
)
from structuring.protocol import (
    ConversationTurn,
    ExtractionResult,
    PendingItem,
    PendingItemStatus,
    PromptContext,
    RequirementDocument,
    RequirementDraft,
    ValidationResult,
)
from structuring.schema import merge_requirement_draft


class StructuringEngine:
    def __init__(self, skill_manager, retriever, ai_client, config: dict | None = None):
        self._skills = skill_manager
        self._retriever = retriever
        self._ai = ai_client
        self._extractor = ExtractorAgent(ai_client)
        self._atomic_action_planner = AtomicActionPlannerAgent(ai_client)
        cfg = config or {}
        self._max_rounds = cfg.get("max_rounds", 100)

    def process(self, user_input: str) -> dict:
        document, skill_name, extracted = self.process_structured(user_input)
        status = "invalid" if extracted.status == "invalid" else ("complete" if not extracted.pending_items else "need_more_info")
        return {
            "matched_skills": [skill_name],
            "extracted_fields": extracted.raw_fields,
            "pending_items": [item.model_dump() for item in extracted.pending_items],
            "similar_cases": [],
            "structured_card": document.model_dump() if status == "complete" else None,
            "status": status,
        }

    def process_structured(self, user_input: str) -> tuple[RequirementDraft | RequirementDocument, str, ExtractionResult]:
        skill = self._skills.best_match(user_input)
        if skill is None:
            logger.info("No direct skill match, continue structured extraction in generic mode")
            context = self._build_context("generic", {}, user_input, [])
            logger.info(
                "Structured extraction start: skill={} current_document_present={} pending_items={} history={}",
                context.skill_name,
                context.current_document is not None,
                len(context.pending_items),
                len(context.conversation_history),
            )
            extracted, _ = self._extract_requirement(context)
            logger.info(
                "Structured extraction complete: skill={} document_present={} document_summary={} pending_items={} status={}",
                "generic",
                extracted.document is not None,
                self._document_summary(extracted.document),
                len(extracted.pending_items),
                extracted.status.value,
            )
            return extracted.document, "generic", extracted

        skill_name = skill["skill"]
        logger.info(f"Matched skill: {skill_name}")
        similar = self._retriever.search(user_input, activity_type=skill_name)
        context = self._build_context(skill_name, skill, user_input, similar)
        logger.info(
            "Structured extraction start: skill={} current_document_present={} pending_items={} history={} similar_cases={}",
            context.skill_name,
            context.current_document is not None,
            len(context.pending_items),
            len(context.conversation_history),
            len(context.similar_cases),
        )
        extracted, _ = self._extract_requirement(context)
        logger.info(
            "Structured extraction complete: skill={} document_present={} document_summary={} pending_items={} status={}",
            skill_name,
            extracted.document is not None,
            self._document_summary(extracted.document),
            len(extracted.pending_items),
            extracted.status.value,
        )
        return extracted.document, skill_name, extracted

    def refine(self, user_input: str, skill_name: str, extracted_so_far: dict) -> dict:
        extracted, merged, pending_after = self._refine_structured_legacy(user_input, skill_name, extracted_so_far)
        status = "complete" if not pending_after else "need_more_info"
        logger.info(f"refine merged={len(merged)} pending={len(pending_after)}")
        return {
            "matched_skills": [skill_name],
            "extracted_fields": merged,
            "pending_items": [item.model_dump() for item in pending_after],
            "similar_cases": [],
            "structured_card": extracted.document.model_dump() if status == "complete" else None,
            "status": status,
        }

    def _refine_structured_legacy(
        self,
        user_input: str,
        skill_name: str,
        extracted_so_far: dict,
    ) -> tuple[ExtractionResult, dict, list[PendingItem]]:
        skill = self._skills.get(skill_name)
        if not skill:
            raise ValueError(f"Skill '{skill_name}' not found")

        pending = [self._to_pending_item(field) for field in self._skills.get_pending_items(skill_name, extracted_so_far)]
        context = self._build_context(skill_name, skill, user_input, [], pending)
        messages = build_refine_prompt(user_input, skill, extracted_so_far, [item.model_dump() for item in pending])
        trace = self._extract_json_trace(messages)
        new_fields = trace.parsed
        merged = {**extracted_so_far}
        if isinstance(new_fields, dict):
            for k, v in new_fields.items():
                if v is not None:
                    merged[k] = v

        extracted, _ = self._build_requirement_from_flat(context, merged)
        if trace.parse_error:
            extracted = ExtractionResult.model_validate(
                {
                    **extracted.model_dump(),
                    "status": "invalid",
                    "notes": [*extracted.notes, f"LLM parse error: {trace.parse_error}"],
                    "raw_response": trace.raw_response,
                    "parse_error": trace.parse_error,
                }
            )
        pending_after = self._pending_items_from_flat(skill_name, merged)
        return extracted, merged, pending_after

    def refine_structured(self, user_input: str, skill_name: str, extracted_so_far: dict) -> ExtractionResult:
        if isinstance(extracted_so_far, ExtractionResult):
            skill = self._skills.get(skill_name) or {}
            context = PromptContext(
                skill_name=skill_name,
                skill_spec=skill,
                current_document=extracted_so_far.document,
                pending_items=extracted_so_far.pending_items,
                conversation_history=[ConversationTurn(role="user", content=user_input)],
                similar_cases=[],
            )
            extracted, _ = self._extract_requirement(context)
            merged_document = merge_requirement_draft(extracted_so_far.document, extracted.document.model_dump())
            extracted = ExtractionResult.model_validate(
                {
                    **extracted.model_dump(),
                    "document": merged_document,
                }
            )
            logger.info("refine structured complete")
            return extracted

        extracted, _, _ = self._refine_structured_legacy(user_input, skill_name, extracted_so_far)
        logger.info("refine structured complete")
        return extracted

    def suggest_final(
        self,
        *,
        session,
        scope: str = "all",
        strictness: str = "balanced",
        include_test_cases: bool = True,
        include_logic: bool = True,
    ) -> dict:
        context = getattr(getattr(session, "_coordinator", None), "context", None)
        if context is None:
            raise ValueError("session context not available")
        current_document = getattr(session, "document", None) or getattr(context, "document", None)
        skill_name = getattr(context, "skill_name", None) or "generic"
        current_payload = self._document_to_payload(current_document)
        logger.info(
            "Suggest-final start: session_id={} stage={} current_document_present={} current_document_summary={} pending_items={} history={}",
            getattr(context, "session_id", None),
            getattr(context, "stage", None),
            current_document is not None,
            self._document_summary(current_document),
            len(getattr(context, "pending_items", []) or []),
            len(getattr(context, "conversation_history", []) or []),
        )
        tool_spec = build_suggestion_tool_spec()
        messages = build_suggestion_prompt(
            current_document=current_payload,
            scope=scope,
            strictness=strictness,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
            session_id=getattr(context, "session_id", None),
            current_stage=getattr(context, "stage", None),
            skill_name=skill_name,
        )
        if hasattr(self._ai, "chat_with_tool"):
            trace = self._ai.chat_with_tool(
                messages,
                tool_name=tool_spec["name"],
                tool_description=tool_spec["description"],
                tool_parameters=tool_spec["parameters"],
                temperature=0.3,
                max_tokens=8192,
            )
        else:
            trace = self._extract_json_trace(messages)
        parsed = trace.parsed if isinstance(trace.parsed, dict) else {}
        suggested_payload = None
        load_error: ValueError | None = None
        try:
            suggested_payload = self._load_suggested_document(
                parsed,
                current_payload,
                skill_name=skill_name,
                strictness=strictness,
                scope=scope,
                include_test_cases=include_test_cases,
                include_logic=include_logic,
            )
        except ValueError as exc:
            load_error = exc

        if suggested_payload is None:
            raise ValueError(str(load_error) if load_error is not None else "suggest-final requires a suggested_document object in the tool response")
        completed_payload = self._complete_suggestion_document(
            current_payload,
            suggested_payload,
            skill_name=skill_name,
            strictness=strictness,
            scope=scope,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
        )
        diff_summary = self._diff_documents(current_payload, completed_payload)
        remaining_gaps = self._remaining_gaps_from_document(completed_payload)
        confidence = self._suggestion_confidence(diff_summary, remaining_gaps, current_payload, completed_payload)
        suggestion_id = f"sug_{uuid4().hex[:12]}"
        suggestion_payload = {
            "suggestion_id": suggestion_id,
            "scope": scope,
            "strictness": strictness,
            "status": "suggested",
            "current_document": current_payload,
            "suggested_document": completed_payload,
            "diff_summary": diff_summary,
            "remaining_gaps": remaining_gaps,
            "confidence": confidence,
            "notes": self._suggestion_notes(scope, strictness, include_test_cases, include_logic, remaining_gaps),
            "created_at": datetime.now(timezone.utc).astimezone().isoformat(),
        }
        if not hasattr(context, "suggestion_cache") or getattr(context, "suggestion_cache", None) is None:
            context.suggestion_cache = {}
        context.suggestion_cache[suggestion_id] = suggestion_payload
        context.latest_suggestion_id = suggestion_id
        context.latest_suggestion = suggestion_payload
        logger.info(
            "Suggest-final complete: session_id={} stage={} current_document_summary={} suggested_document_summary={} diff_items={} remaining_gaps={} confidence={}",
            getattr(context, "session_id", None),
            getattr(context, "stage", None),
            self._document_summary(current_payload),
            self._document_summary(completed_payload),
            len(diff_summary),
            len(remaining_gaps),
            confidence,
        )
        return {
            "session_id": getattr(context, "session_id", None),
            "status": suggestion_payload["status"],
            "current_stage": getattr(context, "stage", "start"),
            "current_document": current_payload or None,
            "suggested_document": completed_payload or None,
            "diff_summary": diff_summary,
            "remaining_gaps": remaining_gaps,
            "confidence": confidence,
            "notes": suggestion_payload["notes"],
            "needs_confirmation": True,
            "suggestion_id": suggestion_id,
        }

    def apply_suggestion(
        self,
        *,
        session,
        suggested_document: dict | None = None,
        suggestion_id: str | None = None,
    ) -> dict:
        context = getattr(getattr(session, "_coordinator", None), "context", None)
        if context is None:
            raise ValueError("session context not available")
        if not hasattr(context, "suggestion_cache") or getattr(context, "suggestion_cache", None) is None:
            context.suggestion_cache = {}
        current_document = getattr(session, "document", None) or getattr(context, "document", None)
        current_payload = self._document_to_payload(current_document)
        if suggested_document is None:
            if not suggestion_id:
                raise ValueError("suggested_document or suggestion_id is required")
            cached = getattr(context, "suggestion_cache", {}).get(suggestion_id)
            if not cached:
                raise ValueError(f"suggestion '{suggestion_id}' not found")
            suggested_document = cached.get("suggested_document")
        if not isinstance(suggested_document, dict):
            suggested_document = self._document_to_payload(suggested_document)
        merged = self._sanitize_final_draft_document(suggested_document)
        merged_document = merged
        if current_document is not None and hasattr(current_document, "model_validate"):
            try:
                merged_document = current_document.__class__.model_validate(merged)
            except ValidationError as exc:
                logger.exception(
                    "apply_suggestion validation failed",
                    session_id=getattr(context, "session_id", None),
                    suggestion_id=suggestion_id,
                    document=merged,
                    current_document=self._document_to_payload(current_document),
                )
                raise
        context.document = merged_document
        if hasattr(session, "_coordinator"):
            session._coordinator.context.document = merged_document
            session._coordinator.context.latest_suggestion_id = suggestion_id
            session._coordinator.context.latest_suggestion = None
        diff_summary = self._diff_documents(current_payload, self._document_to_payload(merged_document))
        pending_items = []
        if hasattr(session, "_coordinator") and getattr(session._coordinator, "_skill_manager", None) is not None:
            pending_items = session._coordinator._derive_pending_items(
                context.skill_name or "generic",
                merged_document,
                [],
            )
        return {
            "session_id": getattr(context, "session_id", None),
            "status": "applied",
            "current_stage": getattr(context, "stage", "start"),
            "document": self._document_to_payload(merged_document),
            "diff_summary": diff_summary,
            "pending_items": [item.model_dump() for item in pending_items],
            "notes": [f"applied suggestion {suggestion_id}"] if suggestion_id else [],
            "llm_raw_response": None,
            "llm_parse_error": None,
        }

    def generate_test_plans(self, *, session, case_ids: list[str]) -> dict:
        context = getattr(getattr(session, "_coordinator", None), "context", None)
        if context is None:
            raise ValueError("session context not available")
        document = getattr(context, "document", None)
        if document is None:
            raise ValueError("session document is required")
        if not case_ids:
            raise ValueError("case_ids is required")
        if not hasattr(document, "model_dump"):
            raise ValueError("session document is required")

        payload = document.model_dump(exclude_none=True)
        test_cases = payload.get("test_cases") or []
        existing_plans = payload.get("atomic_action_plans") or []
        case_by_id: dict[str, dict] = {}
        for item in test_cases:
            if isinstance(item, dict) and item.get("case_id"):
                case_by_id[str(item["case_id"])] = item
        plan_by_case_id: dict[str, dict] = {}
        for plan in existing_plans:
            if isinstance(plan, dict) and plan.get("case_id"):
                plan_by_case_id[str(plan["case_id"])] = plan

        generated_case_ids: list[str] = []
        skipped_case_ids: list[str] = []
        failed_case_ids: list[str] = []
        generated_plans: list[dict] = []

        for case_id in case_ids:
            case = case_by_id.get(case_id)
            if case is None:
                failed_case_ids.append(case_id)
                continue
            if case_id in plan_by_case_id:
                skipped_case_ids.append(case_id)
                continue
            try:
                planner_context = PromptContext.model_validate(
                    {
                        "skill_name": getattr(context, "skill_name", None) or "generic",
                        "skill_spec": {},
                        "current_document": document,
                        "pending_items": list(getattr(context, "pending_items", []) or []),
                        "conversation_history": list(getattr(context, "conversation_history", []) or []),
                        "similar_cases": list(getattr(context, "similar_cases", []) or []),
                    }
                )
                plan = self._atomic_action_planner.plan(planner_context, case)
                plan_payload = plan.model_dump(exclude_none=True)
                generated_plans.append(plan_payload)
                plan_by_case_id[case_id] = plan_payload
                generated_case_ids.append(case_id)
            except Exception as exc:
                logger.exception("atomic action plan generation failed", case_id=case_id, session_id=getattr(context, "session_id", None))
                failed_case_ids.append(case_id)

        merged_plans = [plan for plan in existing_plans if isinstance(plan, dict)]
        for plan in generated_plans:
            merged_plans = [item for item in merged_plans if not (isinstance(item, dict) and item.get("case_id") == plan.get("case_id"))]
            merged_plans.append(plan)

        normalized_document = document.__class__.model_validate({**payload, "atomic_action_plans": merged_plans})
        context.document = normalized_document
        if hasattr(session, "_coordinator"):
            session._coordinator.context.document = normalized_document
        return {
            "status": "updated" if generated_case_ids else "noop",
            "generated_case_ids": generated_case_ids,
            "skipped_case_ids": skipped_case_ids,
            "failed_case_ids": failed_case_ids,
            "atomic_action_plans": merged_plans,
            "document_summary": self._document_summary(normalized_document),
        }

    def export_test_artifacts(self, *, session, case_ids: list[str]) -> dict:
        context = getattr(getattr(session, "_coordinator", None), "context", None)
        if context is None:
            raise ValueError("session context not available")
        document = getattr(context, "document", None)
        if document is None:
            raise ValueError("session document is required")
        if not case_ids:
            raise ValueError("case_ids is required")
        payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else {}
        test_cases = [item for item in (payload.get("test_cases") or []) if isinstance(item, dict) and item.get("case_id") in case_ids]
        atomic_action_plans = [item for item in (payload.get("atomic_action_plans") or []) if isinstance(item, dict) and item.get("case_id") in case_ids]
        skipped_case_ids = [case_id for case_id in case_ids if case_id not in {item.get("case_id") for item in atomic_action_plans}]
        return {
            "session_id": getattr(context, "session_id", None),
            "exported_at": datetime.now(timezone.utc).astimezone().isoformat(),
            "test_cases": test_cases,
            "atomic_action_plans": atomic_action_plans,
            "skipped_case_ids": skipped_case_ids,
        }

    def backfill_test_cases(
        self,
        *,
        session,
        count: int = 3,
        strictness: str = "balanced",
        include_logic: bool = True,
    ) -> dict:
        context = getattr(getattr(session, "_coordinator", None), "context", None)
        if context is None:
            raise ValueError("session context not available")
        document = getattr(context, "document", None)
        if document is None:
            raise ValueError("session document is required")
        if not hasattr(document, "model_dump"):
            raise ValueError("session document is required")

        current_payload = document.model_dump(exclude_none=True)
        tool_spec = build_backfill_test_cases_tool_spec()
        messages = build_backfill_test_cases_prompt(
            current_document=current_payload,
            count=count,
            strictness=strictness,
            include_logic=include_logic,
            session_id=getattr(context, "session_id", None),
            current_stage=getattr(context, "stage", None),
            skill_name=getattr(context, "skill_name", None) or "generic",
        )
        if hasattr(self._ai, "chat_with_tool"):
            trace = self._ai.chat_with_tool(
                messages,
                tool_name=tool_spec["name"],
                tool_description=tool_spec["description"],
                tool_parameters=tool_spec["parameters"],
                temperature=0.3,
                max_tokens=8192,
            )
        else:
            trace = self._extract_json_trace(messages)
        parsed = trace.parsed if isinstance(trace.parsed, dict) else {}
        document_patch = parsed.get("document_patch") if isinstance(parsed, dict) else None
        if isinstance(document_patch, str):
            document_patch = self._decode_backfill_json_list(document_patch)
        test_cases = None
        atomic_action_plans = None
        if isinstance(document_patch, dict):
            test_cases = document_patch.get("test_cases")
            atomic_action_plans = document_patch.get("atomic_action_plans")
        if test_cases is None:
            test_cases = parsed.get("test_cases") if isinstance(parsed, dict) else None
        if atomic_action_plans is None:
            atomic_action_plans = parsed.get("atomic_action_plans") if isinstance(parsed, dict) else None
        test_cases = self._decode_backfill_json_list(test_cases)
        atomic_action_plans = self._decode_backfill_json_list(atomic_action_plans)
        if not isinstance(test_cases, list) or not isinstance(atomic_action_plans, list):
            raise ValueError("backfill_test_cases requires test_cases and atomic_action_plans in the tool response")

        normalized_cases = [self._normalize_backfill_test_case_item(item) for item in test_cases if isinstance(item, dict)]
        normalized_plans = [self._normalize_backfill_atomic_action_plan_item(item) for item in atomic_action_plans if isinstance(item, dict)]
        merged_payload = self._merge_backfill_artifacts(current_payload, normalized_cases, normalized_plans)
        merged_payload = self._assign_backfill_ids(merged_payload)
        document_cls = document.__class__ if isinstance(document, BaseModel) else RequirementDraft
        normalized_document = document_cls.model_validate(merged_payload)
        context.document = normalized_document
        if hasattr(session, "_coordinator"):
            session._coordinator.context.document = normalized_document
        generated_test_cases = len(normalized_cases)
        generated_atomic_action_plans = len(normalized_plans)
        return {
            "status": "backfilled",
            "generated_test_cases": generated_test_cases,
            "merged_test_cases": len(merged_payload.get("test_cases") or []),
            "generated_atomic_action_plans": generated_atomic_action_plans,
            "merged_atomic_action_plans": len(merged_payload.get("atomic_action_plans") or []),
            "document_summary": self._document_summary(normalized_document),
            "document": merged_payload,
            "llm_raw_response": getattr(trace, "raw_response", None),
            "llm_parse_error": getattr(trace, "parse_error", None),
        }

    def _decode_backfill_json_list(self, value):
        decoded = value
        for _ in range(2):
            if not isinstance(decoded, str):
                break
            decoded = self._loads_maybe_escaped_json(decoded)
        return decoded

    def _load_suggested_document(
        self,
        payload: dict,
        current_payload: dict,
        *,
        skill_name: str = "generic",
        strictness: str = "balanced",
        scope: str = "all",
        include_test_cases: bool = True,
        include_logic: bool = True,
    ) -> dict:
        payload = payload if isinstance(payload, dict) else {}
        suggested_payload = payload.get("suggested_document")
        if suggested_payload is None:
            raise ValueError("suggest-final requires a suggested_document object in the tool response")
        suggested_payload = self._extract_suggested_document_payload({"suggested_document": suggested_payload})
        if suggested_payload is None:
            raise ValueError("suggested_document must be an object")
        if not self._looks_like_draft_payload(suggested_payload):
            raise ValueError("suggested_document must look like a RequirementDraft payload")
        suggested_payload = self._normalize_draft_like_payload(suggested_payload)
        return self._coerce_suggestion_to_draft(
            current_payload,
            suggested_payload,
            skill_name=skill_name,
            strictness=strictness,
            scope=scope,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
        )

    def _complete_suggestion_document(
        self,
        current_payload: dict,
        suggested_payload: dict,
        *,
        skill_name: str,
        strictness: str,
        scope: str,
        include_test_cases: bool,
        include_logic: bool,
    ) -> dict:
        base = self._build_requirement_template()
        candidate = self._merge_document_template(base, current_payload if isinstance(current_payload, dict) else {})
        candidate = self._merge_document_template(candidate, suggested_payload if isinstance(suggested_payload, dict) else {})
        candidate = self._coerce_suggestion_to_draft(
            current_payload,
            candidate,
            skill_name=skill_name,
            strictness=strictness,
            scope=scope,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
        )
        candidate = self._sanitize_final_draft_document(candidate)
        template = self._build_requirement_template()
        completed = self._merge_document_template(template, candidate)
        try:
            validated = RequirementDraft.model_validate(completed)
            final_candidate = self._merge_document_template(template, validated.model_dump(exclude_none=False))
            final_candidate = self._coerce_suggestion_to_draft(
                current_payload,
                final_candidate,
                skill_name=skill_name,
                strictness=strictness,
                scope=scope,
                include_test_cases=include_test_cases,
                include_logic=include_logic,
            )
            return self._merge_document_template(template, final_candidate)
        except ValidationError:
            fallback = self._merge_document_template(template, current_payload if isinstance(current_payload, dict) else {})
            validated = RequirementDraft.model_validate(fallback)
            final_candidate = self._merge_document_template(template, validated.model_dump(exclude_none=False))
            final_candidate = self._coerce_suggestion_to_draft(
                current_payload,
                final_candidate,
                skill_name=skill_name,
                strictness=strictness,
                scope=scope,
                include_test_cases=include_test_cases,
                include_logic=include_logic,
            )
            return self._merge_document_template(template, final_candidate)

    def _build_context(
        self,
        skill_name: str,
        skill: dict,
        user_input: str,
        similar_cases: list[dict],
        pending_items: list[PendingItem] | None = None,
    ) -> PromptContext:
        return PromptContext(
            skill_name=skill_name,
            skill_spec=skill,
            current_document=None,
            pending_items=list(pending_items or []),
            conversation_history=[ConversationTurn(role="user", content=user_input)],
            similar_cases=similar_cases,
        )

    def _document_summary(self, document) -> dict:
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

    def _extract_requirement(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        if hasattr(self._ai, "chat_with_tool"):
            return self._extractor.extract(context)
        return self._extract_requirement_legacy(context)

    def _build_requirement_from_flat(self, context: PromptContext, payload: dict) -> tuple[ExtractionResult, dict]:
        normalized = self._normalize_extraction_payload(context, payload)
        return ExtractionResult.model_validate(normalized), normalized.get("raw_fields", {})

    def _extract_requirement_legacy(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        messages = build_extraction_prompt(context)
        trace = self._extract_json_trace(messages)
        normalized = self._normalize_extraction_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        result = ExtractionResult.model_validate(normalized)
        return result, normalized.get("raw_fields", {})

    def _normalize_extraction_payload(
        self,
        context: PromptContext,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
        strict_document: bool = False,
    ) -> dict:
        payload = self._normalize_llm_keys(payload)
        missing_required = self._missing_extraction_keys(payload)
        status = payload.get("status", "need_more_info")
        raw_fields = payload.get("extracted_fields")
        if raw_fields is None:
            raw_fields = {k: v for k, v in payload.items() if k not in {"status", "pending_items", "confidence", "notes"}}
        if not isinstance(raw_fields, dict):
            raw_fields = {}

        document = payload.get("document")
        if document is None:
            if strict_document:
                missing_required.append("document")
                document = RequirementDraft().model_dump()
            else:
                document = self._build_document_from_flat(context)
        elif self._document_requires_draft_status(document):
            status = "need_more_info"
            document = self._normalize_draft_document(document)
            notes = [str(note) for note in payload.get("notes", [])]
            notes.append("Document still contains draft-shaped sections and cannot be marked complete yet")
            payload["notes"] = notes
        elif status != "complete":
            document = self._normalize_draft_document(document)

        pending_items = payload.get("pending_items", [])
        if not isinstance(pending_items, list):
            pending_items = []
        notes = [str(note) for note in payload.get("notes", [])]
        if parse_error:
            status = "invalid"
            if not pending_items:
                pending_items = [
                    {
                        "path": "model_output_unstructured",
                        "status": "blocked",
                        "reason": "model output unstructured",
                        "priority": "high",
                        "source": "extraction",
                        "blocking_by": [],
                    }
                ]
            notes.append(f"LLM parse error: {parse_error}")
        if missing_required:
            notes.append("LLM tool output incomplete: missing required fields " + ", ".join(missing_required))
            if strict_document and "document" in missing_required:
                raise ValueError("LLM tool output incomplete: missing required fields document")

        return {
            "status": status,
            "document": document,
            "pending_items": [self._to_pending_item(field).model_dump() for field in pending_items],
            "confidence": payload.get("confidence", 0.8),
            "notes": notes,
            "raw_fields": raw_fields,
            "raw_response": raw_response,
            "parse_error": parse_error,
        }

    def _normalize_patch_payload(
        self,
        context: PromptContext,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
    ) -> dict:
        payload = self._normalize_llm_keys(payload)
        status = payload.get("status", "need_more_info")
        notes = [str(note) for note in payload.get("notes", [])]
        document_patch = payload.get("document_patch")
        if document_patch is None and isinstance(payload.get("document"), dict):
            document_patch = payload["document"]
            notes.append("LLM returned document in patch mode; accepted as document_patch")
        if document_patch is None:
            document_patch = {}
        elif hasattr(document_patch, "model_dump"):
            document_patch = document_patch.model_dump(exclude_none=True)
        if not isinstance(document_patch, dict):
            document_patch = {}

        current_document = context.current_document
        if current_document is None:
            current_document = RequirementDraft()
        elif isinstance(current_document, dict):
            current_document = RequirementDraft.model_validate(current_document)
        merged_document = merge_requirement_draft(current_document, document_patch)
        pending_items = payload.get("pending_items", [])
        if not isinstance(pending_items, list):
            pending_items = []

        if parse_error:
            status = "invalid"
            if not pending_items:
                pending_items = [
                    {
                        "path": "model_output_unstructured",
                        "status": "blocked",
                        "reason": "model output unstructured",
                        "priority": "high",
                        "source": "patch",
                        "blocking_by": [],
                    }
                ]
            notes.append(f"LLM parse error: {parse_error}")

        return {
            "status": status,
            "document": self._normalize_draft_document(merged_document),
            "document_patch": document_patch,
            "pending_items": [self._to_pending_item(field).model_dump() for field in pending_items],
            "confidence": payload.get("confidence", 0.8),
            "notes": notes,
            "raw_fields": payload.get("extracted_fields", {}),
            "raw_response": raw_response,
            "parse_error": parse_error,
        }

    def _document_requires_draft_status(self, document: dict) -> bool:
        if not isinstance(document, dict):
            return False

        normalized = self._normalize_document_keys(document)
        if any(key in normalized for key in {"activity", "checkin", "time", "eligibility", "participation", "exception_rules", "data_requirements"}):
            return True

        return (
            self._items_look_like_draft_source_facts(normalized.get("source_facts", []))
            or self._items_look_like_draft_derived_logic(normalized.get("derived_logic", []))
            or self._items_look_like_draft_test_cases(normalized.get("test_cases", []))
        )

    def _items_look_like_draft_source_facts(self, items) -> bool:
        required = {"fact_id", "fact_type", "text", "confidence"}
        draft_markers = {"id", "content", "quote"}
        return self._items_have_draft_shape(items, required, draft_markers)

    def _items_look_like_draft_derived_logic(self, items) -> bool:
        required = {"logic_id", "logic_type", "name", "confidence"}
        draft_markers = {"id", "description"}
        return self._items_have_draft_shape(items, required, draft_markers)

    def _items_look_like_draft_test_cases(self, items) -> bool:
        required = {"case_id", "title", "test_level", "priority", "type", "confidence"}
        draft_markers = {"id", "group", "scenario", "expected"}
        return self._items_have_draft_shape(items, required, draft_markers)

    def _items_have_draft_shape(self, items, required: set[str], draft_markers: set[str]) -> bool:
        if not isinstance(items, list):
            return False
        for item in items:
            if not isinstance(item, dict):
                continue
            keys = set(item)
            if keys & draft_markers:
                return True
            if keys and not required.issubset(keys):
                return True
        return False

    def _normalize_llm_keys(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {}

        normalized = {}
        for key, value in payload.items():
            if key == "status":
                mapped = "status"
            elif key == "document":
                mapped = "document"
            elif key == "document_patch":
                mapped = "document_patch"
            elif key in {"PendingItems", "pending_items"}:
                mapped = "pending_items"
            elif key == "confidence":
                mapped = "confidence"
            elif key == "notes":
                mapped = "notes"
            elif key in {"raw_fields", "extracted_fields"}:
                mapped = "extracted_fields"
            elif key in {"suggested_question", "suggestedQuestions"}:
                mapped = "suggested_question"
            else:
                mapped = key

            normalized[mapped] = value

        if isinstance(normalized.get("document"), dict):
            normalized["document"] = self._normalize_document_keys(normalized["document"])
        if isinstance(normalized.get("pending_items"), list):
            normalized["pending_items"] = [self._normalize_pending_item(item) for item in normalized["pending_items"]]
        return normalized

    def _normalize_document_keys(self, document: dict) -> dict:
        if not isinstance(document, dict):
            return document
        key_map = {
            "schema版本": "schema_version",
            "schema_version": "schema_version",
            "元数据": "metadata",
            "metadata": "metadata",
            "事实": "source_facts",
            "source_facts": "source_facts",
            "逻辑": "derived_logic",
            "derived_logic": "derived_logic",
            "用例": "test_cases",
            "test_cases": "test_cases",
            "覆盖": "coverage",
            "coverage": "coverage",
            "审计": "audit",
            "audit": "audit",
            "DerivedLogic": "derived_logic",
            "SourceFacts": "source_facts",
            "TestCases": "test_cases",
            "activity": "activity",
            "checkin": "checkin",
            "time": "time",
            "eligibility": "eligibility",
            "participation": "participation",
            "exception_rules": "exception_rules",
            "data_requirements": "data_requirements",
        }
        normalized = {}
        for key, value in document.items():
            normalized[key_map.get(key, key)] = value
        return normalized

    def _normalize_draft_document(self, document: dict) -> dict:
        if not isinstance(document, dict):
            return document
        normalized = self._normalize_document_keys(document)
        if isinstance(normalized.get("source_facts"), list):
            normalized["source_facts"] = [self._normalize_source_fact_item(item) for item in normalized["source_facts"]]
        if isinstance(normalized.get("derived_logic"), list):
            normalized["derived_logic"] = [self._normalize_derived_logic_item(item) for item in normalized["derived_logic"]]
        if isinstance(normalized.get("test_cases"), list):
            normalized["test_cases"] = [self._normalize_test_case_item(item) for item in normalized["test_cases"]]
        return dict(normalized)

    def _normalize_source_fact_item(self, item):
        if not isinstance(item, dict):
            return item
        key_map = {"id": "fact_id", "factId": "fact_id", "content": "text", "fact": "text", "type": "fact_type"}
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        return normalized

    def _normalize_derived_logic_item(self, item):
        if not isinstance(item, dict):
            return item
        key_map = {"id": "logic_id", "logicId": "logic_id", "description": "name", "logic": "name", "type": "logic_type"}
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        return normalized

    def _normalize_test_case_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"case_id": None, "title": text, "test_level": "ui", "priority": "P1", "type": "positive"} if text else item
        key_map = {
            "id": "case_id",
            "caseId": "case_id",
            "test_case_id": "case_id",
            "testCaseId": "case_id",
            "scenario": "title",
            "name": "title",
            "description": "title",
            "related_logic_ids": "linked_logic_ids",
        }
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        normalized.pop("scenario", None)
        normalized.pop("name", None)
        normalized.pop("description", None)
        normalized.pop("test_case_id", None)
        normalized.pop("testCaseId", None)
        related_fact_ids = normalized.pop("related_fact_ids", None)
        if related_fact_ids:
            related_tags = [str(entry) for entry in self._normalize_string_list(related_fact_ids)]
            tags = normalized.get("tags")
            normalized["tags"] = [*(tags or []), *related_tags] if isinstance(tags, list) else related_tags
        normalized["preconditions"] = self._normalize_precondition_list(normalized.get("preconditions"))
        normalized["steps"] = self._normalize_test_step_list(normalized.get("steps"))
        if isinstance(normalized.get("assertions"), list):
            normalized["assertions"] = [self._normalize_test_assertion_item(entry) for entry in normalized["assertions"]]
        elif isinstance(normalized.get("expected_results"), list):
            normalized["assertions"] = [self._normalize_test_assertion_item({"description": entry}) for entry in normalized.pop("expected_results")]
        if isinstance(normalized.get("test_data"), list):
            normalized["test_data"] = [self._normalize_test_data_item(entry) for entry in normalized["test_data"]]
        group = normalized.pop("group", None)
        if group:
            tags = normalized.get("tags")
            if isinstance(tags, list):
                normalized["tags"] = [*tags, group]
            else:
                normalized["tags"] = [group]
        return normalized

    def _normalize_backfill_test_case_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"case_id": None, "title": text, "test_level": "ui", "priority": "P1", "type": "positive"} if text else item
        key_map = {
            "id": "case_id",
            "caseId": "case_id",
            "test_case_id": "case_id",
            "testCaseId": "case_id",
            "scenario": "title",
            "name": "title",
            "description": "title",
            "related_logic_ids": "linked_logic_ids",
        }
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        normalized.pop("scenario", None)
        normalized.pop("name", None)
        normalized.pop("description", None)
        normalized.pop("test_case_id", None)
        normalized.pop("testCaseId", None)
        category = normalized.pop("category", None)
        related_fact_ids = normalized.pop("related_fact_ids", None)
        if related_fact_ids:
            related_tags = [str(entry) for entry in self._normalize_string_list(related_fact_ids)]
            tags = normalized.get("tags")
            normalized["tags"] = [*(tags or []), *related_tags] if isinstance(tags, list) else related_tags
        if category:
            tags = normalized.get("tags")
            category_tags = self._normalize_string_list(category)
            normalized["tags"] = [*(tags or []), *category_tags] if isinstance(tags, list) else category_tags
        normalized["preconditions"] = self._normalize_precondition_list(normalized.get("preconditions"))
        normalized["steps"] = self._normalize_backfill_test_step_list(normalized.get("steps"))
        if isinstance(normalized.get("assertions"), list):
            normalized["assertions"] = [self._normalize_backfill_test_assertion_item(entry) for entry in normalized["assertions"]]
        elif isinstance(normalized.get("expected_results"), list):
            normalized["assertions"] = [self._normalize_backfill_test_assertion_item({"description": entry}) for entry in normalized.pop("expected_results")]
        if isinstance(normalized.get("test_data"), list):
            normalized["test_data"] = [self._normalize_test_data_item(entry) for entry in normalized["test_data"]]
        group = normalized.pop("group", None)
        if group:
            tags = normalized.get("tags")
            if isinstance(tags, list):
                normalized["tags"] = [*tags, group]
            else:
                normalized["tags"] = [group]
        normalized["linked_logic_ids"] = self._normalize_string_list(normalized.get("linked_logic_ids"))
        if "test_level" in normalized:
            normalized["test_level"] = self._normalize_backfill_test_level(normalized.get("test_level"))
        if "type" in normalized:
            normalized["type"] = self._normalize_backfill_test_type(normalized.get("type"))
        return normalized

    def _normalize_backfill_test_step_list(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [self._normalize_backfill_test_step_item(entry) for entry in value if entry is not None]

    def _normalize_backfill_test_step_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"kind": "click", "scope": "test_case", "action": text, "target": None, "expected": None, "must_be_true": True, "blocking": True, "priority": "high", "notes": []} if text else item
        normalized = dict(item)
        normalized.pop("order", None)
        if "description" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("description")
        if "detail" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("detail")
        if "step_id" in normalized and normalized["step_id"] is not None:
            normalized["step_id"] = str(normalized["step_id"])
        normalized["kind"] = self._normalize_backfill_step_kind(normalized.get("kind"), normalized)
        if "action" not in normalized:
            normalized["action"] = normalized.get("text") or normalized.get("name")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_backfill_test_assertion_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"kind": "state", "scope": "test_case", "target": None, "expected_value": text, "notes": []} if text else item
        normalized = dict(item)
        if "kind" in normalized and "assert_type" not in normalized:
            normalized["assert_type"] = normalized.pop("kind")
        if "assert_type" in normalized and "kind" not in normalized:
            normalized["kind"] = normalized.pop("assert_type")
        if "description" in normalized and "expected_value" not in normalized:
            normalized["expected_value"] = normalized.pop("description")
        if "field" in normalized and "target" not in normalized:
            normalized["target"] = normalized.pop("field")
        if "key" in normalized and "target" not in normalized:
            normalized["target"] = normalized.pop("key")
        if "operator" in normalized:
            normalized.pop("operator")
        if "expected" in normalized and "expected_value" not in normalized:
            normalized["expected_value"] = normalized.pop("expected")
        normalized.setdefault("kind", "state")
        normalized.setdefault("scope", "test_case")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_precondition_list(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [self._normalize_precondition_item(entry) for entry in value if entry is not None]

    def _normalize_test_step_list(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [self._normalize_test_step_item(entry) for entry in value if entry is not None]

    def _normalize_precondition_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {
                "kind": "account_state",
                "scope": "test_case",
                "value": text,
                "must_be_true": True,
                "blocking": True,
                "priority": "high",
                "notes": [],
            } if text else item
        normalized = dict(item)
        normalized["kind"] = self._normalize_backfill_precondition_kind(normalized.get("kind"))
        normalized["scope"] = self._normalize_backfill_precondition_scope(normalized.get("scope"))
        if "value" not in normalized:
            normalized["value"] = normalized.get("text") or normalized.get("name") or normalized.get("condition") or normalized.get("requirement")
        normalized.setdefault("must_be_true", True)
        normalized.setdefault("blocking", True)
        normalized.setdefault("priority", "high")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_backfill_precondition_kind(self, value):
        text = str(value).strip().lower()
        mapping = {
            "current_location": "current_location",
            "entry_path": "entry_path",
            "account_state": "account_state",
            "user_state": "account_state",
            "activity_state": "feature_state",
            "feature_state": "feature_state",
            "environment_state": "environment_state",
            "data_state": "data_state",
            "user_currency": "data_state",
            "permission_state": "permission_state",
            "sdk_state": "sdk_state",
            "checkin_state": "data_state",
            "state": "account_state",
            "text": "account_state",
        }
        return mapping.get(text, "account_state")

    def _normalize_backfill_precondition_scope(self, value):
        text = str(value).strip().lower()
        mapping = {
            "test_case": "test_case",
            "atomic_plan": "atomic_plan",
            "step": "step",
            "auth": "test_case",
            "activity": "test_case",
            "yuanbao": "test_case",
            "diamond": "test_case",
            "day": "test_case",
            "consecutive_days": "test_case",
        }
        return mapping.get(text, "test_case")

    def _normalize_test_step_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {
                "kind": "click",
                "scope": "test_case",
                "action": text,
                "target": None,
                "expected": None,
                "must_be_true": True,
                "blocking": True,
                "priority": "high",
                "notes": [],
            } if text else item
        normalized = dict(item)
        normalized.pop("order", None)
        if not normalized.get("kind"):
            normalized["kind"] = "assert" if normalized.get("expected") is not None else "click"
        normalized.setdefault("scope", "test_case")
        if "action" not in normalized:
            normalized["action"] = normalized.get("text") or normalized.get("name")
        if "target" not in normalized and normalized.get("selector") is not None:
            normalized["target"] = normalized.get("selector")
        normalized.setdefault("must_be_true", True)
        normalized.setdefault("blocking", True)
        normalized.setdefault("priority", "high")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_test_assertion_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        if "kind" in normalized and "assert_type" not in normalized:
            normalized["assert_type"] = normalized.pop("kind")
        if "description" in normalized and "expected_value" not in normalized:
            normalized["expected_value"] = normalized.pop("description")
        if "field" in normalized and "target" not in normalized:
            normalized["target"] = normalized.pop("field")
        if "key" in normalized and "target" not in normalized:
            normalized["target"] = normalized.pop("key")
        if "operator" in normalized:
            normalized.pop("operator")
        if "expected" in normalized and "expected_value" not in normalized:
            normalized["expected_value"] = normalized.pop("expected")
        normalized.setdefault("assert_type", "state")
        return normalized

    def _normalize_test_data_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        if "field" in normalized and "name" not in normalized:
            normalized["name"] = normalized.pop("field")
        if "key" in normalized and "name" not in normalized:
            normalized["name"] = normalized.pop("key")
        normalized.setdefault("value", None)
        return normalized

    def _normalize_rule_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"when": text, "then": text} if text else item
        normalized = dict(item)
        if "action" in normalized and "then" not in normalized:
            normalized["then"] = normalized.pop("action")
        if "condition" in normalized and "when" not in normalized:
            normalized["when"] = normalized.pop("condition")
        return normalized

    def _normalize_state_change_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"field": text, "from": "", "to": ""} if text else item
        normalized = dict(item)
        if "before" in normalized and "from" not in normalized:
            normalized["from"] = normalized.pop("before")
        if "after" in normalized and "to" not in normalized:
            normalized["to"] = normalized.pop("after")
        return normalized

    def _normalize_branch_rule_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"when": text, "then": text} if text else item
        normalized = dict(item)
        if "action" in normalized and "then" not in normalized:
            normalized["then"] = normalized.pop("action")
        if "condition" in normalized and "when" not in normalized:
            normalized["when"] = normalized.pop("condition")
        return normalized

    def _normalize_pending_item(self, item):
        if isinstance(item, dict):
            normalized = {
                {
                    "path": "path",
                    "路径": "path",
                    "reason": "reason",
                    "原因": "reason",
                    "priority": "priority",
                    "status": "status",
                    "source": "source",
                    "blocking_by": "blocking_by",
                    "field": "field",
                    "name": "name",
                    "ask": "ask",
                    "suggested_question": "suggested_question",
                    "pitfall": "pitfall",
                    "required": "required",
                }.get(key, key): value
                for key, value in item.items()
            }
            if "path" not in normalized:
                normalized["path"] = normalized.get("field") or normalized.get("name") or "unknown"
            normalized.setdefault("status", "missing")
            if "reason" not in normalized:
                normalized["reason"] = (
                    normalized.get("ask")
                    or normalized.get("suggested_question")
                    or normalized.get("pitfall")
                    or "Missing required field"
                )
            if "priority" not in normalized:
                normalized["priority"] = "high" if normalized.get("required", False) else "medium"
            normalized.setdefault("source", "extraction")
            normalized.setdefault("blocking_by", [])
            return normalized
        return item


    def _missing_extraction_keys(self, payload: dict) -> list[str]:
        required = ["status", "document", "pending_items", "confidence"]
        return [key for key in required if key not in payload]

    def _build_document_from_flat(self, context: PromptContext) -> dict:
        return RequirementDraft().model_dump()

    def _extract_json_trace(self, messages: list[dict]) -> LLMJSONTrace:
        if hasattr(self._ai, "extract_json_with_trace"):
            return self._ai.extract_json_with_trace(messages, max_tokens=8192)
        payload = self._ai.extract_json(messages)
        if isinstance(payload, dict):
            return LLMJSONTrace(parsed=payload, raw_response="", parse_error=None)
        return LLMJSONTrace(parsed={}, raw_response="", parse_error="LLM output is not a JSON object")

    def _extract_structured_trace(self, messages: list[dict]) -> LLMJSONTrace:
        return self._extract_json_trace(messages)

    def _pending_items_from_flat(self, skill_name: str, extracted: dict) -> list[PendingItem]:
        pending_items = self._skills.get_pending_items(skill_name, extracted)
        return [self._to_pending_item(field) for field in pending_items]

    def _to_missing_field(self, field) -> dict:
        item = self._to_pending_item(field)
        return {
            "path": item.path,
            "reason": item.reason,
            "priority": item.priority.value,
        }

    def _to_pending_item(self, field: dict | PendingItem | str) -> PendingItem:
        if isinstance(field, PendingItem):
            return field
        if isinstance(field, str):
            return PendingItem.model_validate(
                {
                    "path": field,
                    "status": "missing",
                    "reason": "Missing required field",
                    "priority": "medium",
                    "source": "extraction",
                    "blocking_by": [],
                }
            )
        if "path" in field and "reason" in field:
            payload = {
                "path": field["path"],
                "status": field.get("status", "missing"),
                "reason": field["reason"],
                "priority": field.get("priority", "medium"),
                "source": field.get("source", "extraction"),
                "quality": field.get("quality", "clear"),
                "details": field.get("details", []),
                "blocking_by": field.get("blocking_by", []),
            }
            return PendingItem.model_validate(payload)
        if "field" in field and ("reason" in field or "suggested_question" in field or "ask" in field):
            return PendingItem.model_validate(
                {
                    "path": field["field"],
                    "status": field.get("status", "missing"),
                    "reason": field.get("reason") or field.get("suggested_question") or field.get("ask") or "Missing required field",
                    "priority": field.get("priority", "medium"),
                    "source": field.get("source", "extraction"),
                    "quality": field.get("quality", "clear"),
                    "details": field.get("details", []),
                    "blocking_by": field.get("blocking_by", []),
                }
            )
        return PendingItem.model_validate(
            {
                "path": field.get("path") or field.get("路径") or field.get("field") or field.get("name") or "unknown",
                "status": field.get("status", "missing"),
                "reason": field.get("reason")
                or field.get("原因")
                or field.get("ask")
                or field.get("suggested_question")
                or field.get("pitfall")
                or "Missing required field",
                "priority": "high" if field.get("required", False) else "medium",
                "source": field.get("source", "extraction"),
                "quality": field.get("quality", "clear"),
                "details": field.get("details", []),
                "blocking_by": field.get("blocking_by", []),
            }
        )

    def _match_by_llm(self, user_input: str) -> list[dict]:
        if not hasattr(self._ai, "chat"):
            return []
        skill_aliases = {name: skill.get("aliases", [name]) for name, skill in self._skills._skills.items()}
        prompt = (
            "请选择最匹配的 skill，若都不匹配则返回 null。\n"
            + "\n".join(f"- {name}: aliases={aliases}" for name, aliases in skill_aliases.items())
            + f"\n\n用户输入:\n{user_input}\n\n只返回 skill 名或 null。"
        )
        response = self._ai.chat([{"role": "user", "content": prompt}], temperature=0.1).strip()
        if response.lower() in ("null", "none", ""):
            return []
        matched = self._skills.get(response.replace('"', "").replace("'", ""))
        return [matched] if matched else []

    def _document_to_payload(self, document):
        if document is None:
            return {}
        if hasattr(document, "model_dump"):
            return document.model_dump(exclude_none=True)
        if isinstance(document, dict):
            return dict(document)
        return {}

    def _build_suggested_document(
        self,
        current_payload: dict,
        *,
        skill_name: str,
        scope: str,
        strictness: str,
        include_test_cases: bool,
        include_logic: bool,
    ) -> dict:
        payload = self._normalize_draft_like_payload(current_payload)
        payload.setdefault("schema_version", "draft")
        payload["metadata"] = self._fill_metadata(payload.get("metadata"), skill_name)
        if not include_logic:
            payload["derived_logic"] = []
        if not include_test_cases:
            payload["test_cases"] = []
        payload = self._fill_ids_and_defaults(payload, strictness=strictness)
        if scope == "requirement":
            payload["test_cases"] = payload.get("test_cases", [])
        return payload

    def _fill_metadata(self, metadata, skill_name: str) -> dict:
        base = {}
        if isinstance(metadata, dict):
            base = dict(metadata)
        now = datetime.now(timezone.utc).astimezone().isoformat()
        if not base.get("project_id"):
            base["project_id"] = "demo"
        if not base.get("requirement_id"):
            base["requirement_id"] = f"REQ-{uuid4().hex[:8].upper()}"
        if not base.get("source_type"):
            base["source_type"] = "ai_suggested"
        if base.get("source_uri") is None:
            base["source_uri"] = ""
        if not base.get("language"):
            base["language"] = "zh-CN"
        if not base.get("generated_at"):
            base["generated_at"] = now
        if not base.get("schema_source"):
            base["schema_source"] = f"suggest_final:{skill_name}"
        return base

    def _fill_ids_and_defaults(self, payload: dict, *, strictness: str) -> dict:
        result = dict(payload)
        source_facts = []
        for idx, item in enumerate(result.get("source_facts", []) or [], 1):
            if not isinstance(item, dict):
                continue
            normalized = dict(item)
            normalized["fact_id"] = self._normalize_prefixed_id(normalized.get("fact_id") or f"F-{idx:03d}", "SF", "F")
            if not normalized.get("fact_type"):
                normalized["fact_type"] = "feature"
            if not normalized.get("text"):
                normalized["text"] = normalized.get("name") or normalized.get("description") or normalized.get("content") or "Auto-filled fact"
            normalized.setdefault("confidence", 0.7 if strictness != "strict" else 0.85)
            source_facts.append(normalized)
        result["source_facts"] = source_facts

        derived_logic = []
        for idx, item in enumerate(result.get("derived_logic", []) or [], 1):
            if not isinstance(item, dict):
                continue
            normalized = dict(item)
            normalized["logic_id"] = self._normalize_prefixed_id(normalized.get("logic_id") or f"L-{idx:03d}", "DL", "L")
            if not normalized.get("logic_type"):
                normalized["logic_type"] = "mapping"
            if not normalized.get("name"):
                normalized["name"] = normalized.get("description") or normalized.get("logic") or "Auto-filled logic"
            normalized.setdefault("source_fact_ids", [])
            normalized.setdefault("confidence", 0.65 if strictness != "strict" else 0.8)
            derived_logic.append(normalized)
        result["derived_logic"] = derived_logic

        test_cases = []
        for idx, item in enumerate(result.get("test_cases", []) or [], 1):
            if not isinstance(item, dict):
                continue
            normalized = dict(item)
            normalized["case_id"] = self._normalize_prefixed_id(normalized.get("case_id") or f"TC-{idx:03d}", "TC", "TC")
            normalized.setdefault("title", normalized.get("scenario") or normalized.get("name") or "Auto-filled test case")
            normalized.setdefault("test_level", "ui")
            normalized.setdefault("priority", "P1")
            normalized.setdefault("type", "positive")
            normalized.setdefault("confidence", 0.6 if strictness != "strict" else 0.75)
            test_cases.append(normalized)
        result["test_cases"] = test_cases

        atomic_action_plans = []
        for idx, item in enumerate(result.get("atomic_action_plans", []) or [], 1):
            if not isinstance(item, dict):
                continue
            normalized = dict(item)
            normalized.pop("name", None)
            normalized.pop("trigger", None)
            normalized.pop("steps", None)
            normalized.pop("postconditions", None)
            normalized.pop("rewards", None)
            normalized.pop("group", None)
            normalized["plan_id"] = self._normalize_prefixed_id(normalized.get("plan_id") or f"AP-{idx:03d}", "AAP", "AP")
            if not normalized.get("title"):
                normalized["title"] = normalized.get("name") or normalized.get("scenario") or "Auto-filled atomic action plan"
            if not normalized.get("entry_point"):
                normalized["entry_point"] = normalized.get("trigger") or normalized.get("start_state") or "start"
            normalized["preconditions"] = self._normalize_precondition_list(normalized.get("preconditions"))
            route_steps = normalized.get("route_steps")
            if route_steps is None:
                route_steps = normalized.get("steps")
            normalized["route_steps"] = self._normalize_route_step_list(route_steps)
            normalized["fallback_steps"] = self._normalize_route_step_list(normalized.get("fallback_steps"))
            expected_outcomes = normalized.get("expected_outcomes")
            if expected_outcomes is None:
                expected_outcomes = normalized.get("postconditions") or normalized.get("rewards")
            normalized["expected_outcomes"] = self._normalize_string_list(expected_outcomes)
            normalized.setdefault("confidence", 0.55 if strictness != "strict" else 0.7)
            atomic_action_plans.append(normalized)
        result["atomic_action_plans"] = atomic_action_plans

        return result

    def _assign_backfill_ids(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {}
        result = dict(payload)

        used_case_ids: set[int] = set()
        used_plan_ids: set[int] = set()

        for item in result.get("test_cases") or []:
            if not isinstance(item, dict):
                continue
            case_id = item.get("case_id")
            if isinstance(case_id, str):
                normalized = self._normalize_prefixed_id(case_id, "TC", "TC")
                item["case_id"] = normalized
                match = re.match(r"^TC-(\d+)$", normalized)
                if match:
                    used_case_ids.add(int(match.group(1)))

        for item in result.get("atomic_action_plans") or []:
            if not isinstance(item, dict):
                continue
            plan_id = item.get("plan_id")
            if isinstance(plan_id, str):
                normalized = self._normalize_prefixed_id(plan_id, "AAP", "AP")
                item["plan_id"] = normalized
                match = re.match(r"^AP-(\d+)$", normalized)
                if match:
                    used_plan_ids.add(int(match.group(1)))

        next_case_idx = max(used_case_ids, default=0) + 1
        next_plan_idx = max(used_plan_ids, default=0) + 1

        for item in result.get("test_cases") or []:
            if not isinstance(item, dict):
                continue
            if not item.get("case_id"):
                item["case_id"] = f"TC-{next_case_idx:03d}"
                next_case_idx += 1

        for item in result.get("atomic_action_plans") or []:
            if not isinstance(item, dict):
                continue
            if not item.get("plan_id"):
                item["plan_id"] = f"AP-{next_plan_idx:03d}"
                next_plan_idx += 1
        return result

    def _merge_backfill_artifacts(self, current_payload: dict, test_cases: list[dict], atomic_action_plans: list[dict]) -> dict:
        merged = dict(current_payload) if isinstance(current_payload, dict) else {}
        existing_cases = [item for item in merged.get("test_cases") or [] if isinstance(item, dict)]
        existing_plans = [item for item in merged.get("atomic_action_plans") or [] if isinstance(item, dict)]

        case_ids = {str(item.get("case_id")) for item in existing_cases if item.get("case_id")}
        plan_ids = {str(item.get("plan_id")) for item in existing_plans if item.get("plan_id")}

        for item in test_cases:
            if not isinstance(item, dict):
                continue
            case_id = item.get("case_id")
            if case_id and str(case_id) in case_ids:
                continue
            existing_cases.append(item)
            if case_id:
                case_ids.add(str(case_id))

        for item in atomic_action_plans:
            if not isinstance(item, dict):
                continue
            plan_id = item.get("plan_id")
            if plan_id and str(plan_id) in plan_ids:
                continue
            existing_plans.append(item)
            if plan_id:
                plan_ids.add(str(plan_id))

        merged["test_cases"] = existing_cases
        merged["atomic_action_plans"] = existing_plans
        return merged

    def _extract_suggested_document_payload(self, payload: dict) -> dict | None:
        if not isinstance(payload, dict):
            return None
        candidate = payload.get("suggested_document")
        if candidate is None and self._looks_like_draft_payload(payload):
            candidate = payload
        if candidate is None and isinstance(payload.get("document"), dict):
            candidate = payload.get("document")
        if hasattr(candidate, "model_dump"):
            candidate = candidate.model_dump(exclude_none=True)
        elif isinstance(candidate, str):
            try:
                candidate = json.loads(candidate.replace("\\n", "\n"))
            except json.JSONDecodeError:
                return None
        return candidate if isinstance(candidate, dict) else None

    def _loads_maybe_escaped_json(self, value: str):
        text = value.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            try:
                return json.loads(text.replace("\\n", "\n"))
            except json.JSONDecodeError:
                return value

    def _normalize_draft_like_payload(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {}
        normalized = dict(payload)
        if isinstance(normalized.get("metadata"), dict):
            normalized["metadata"] = dict(normalized["metadata"])
        if isinstance(normalized.get("source_facts"), list):
            normalized["source_facts"] = [item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item for item in normalized["source_facts"] if isinstance(item, (dict, BaseModel))]
        if isinstance(normalized.get("derived_logic"), list):
            normalized["derived_logic"] = [item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item for item in normalized["derived_logic"] if isinstance(item, (dict, BaseModel))]
        if isinstance(normalized.get("test_cases"), list):
            normalized["test_cases"] = [item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item for item in normalized["test_cases"] if isinstance(item, (dict, BaseModel))]
            normalized["test_cases"] = [
                self._normalize_test_case_item(item) if isinstance(item, dict) else item
                for item in normalized["test_cases"]
            ]
        if isinstance(normalized.get("atomic_action_plans"), list):
            normalized["atomic_action_plans"] = [item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item for item in normalized["atomic_action_plans"] if isinstance(item, (dict, BaseModel))]
            normalized["atomic_action_plans"] = [
                self._normalize_atomic_action_plan_item(item) if isinstance(item, dict) else item
                for item in normalized["atomic_action_plans"]
            ]
        return normalized

    def _normalize_atomic_action_plan_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"plan_id": None, "title": text, "entry_point": "start", "expected_outcomes": []} if text else item
        key_map = {
            "id": "plan_id",
            "planId": "plan_id",
            "name": "title",
            "trigger": "entry_point",
            "steps": "route_steps",
            "postconditions": "expected_outcomes",
            "rewards": "expected_outcomes",
            "test_case_id": "case_id",
            "testCaseId": "case_id",
        }
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        for key in ("name", "trigger", "steps", "postconditions", "rewards", "group", "scenario", "test_case_id", "testCaseId"):
            normalized.pop(key, None)
        normalized["preconditions"] = self._normalize_precondition_list(normalized.get("preconditions"))
        normalized["route_steps"] = self._normalize_route_step_list(normalized.get("route_steps"))
        normalized["fallback_steps"] = self._normalize_route_step_list(normalized.get("fallback_steps"))
        if not isinstance(normalized.get("expected_outcomes"), list) and isinstance(normalized.get("expected_results"), list):
            normalized["expected_outcomes"] = self._normalize_string_list(normalized.pop("expected_results"))
        else:
            normalized["expected_outcomes"] = self._normalize_string_list(normalized.get("expected_outcomes"))
        return normalized

    def _normalize_backfill_atomic_action_plan_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"plan_id": None, "case_id": None, "title": text, "route_steps": [], "branch_rules": [], "expected_outcomes": []} if text else item
        key_map = {
            "id": "plan_id",
            "planId": "plan_id",
            "name": "title",
            "steps": "route_steps",
            "test_case_id": "case_id",
            "testCaseId": "case_id",
        }
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        for key in ("name", "trigger", "steps", "postconditions", "rewards", "group", "scenario", "test_case_id", "testCaseId"):
            normalized.pop(key, None)
        actions = normalized.pop("actions", None)
        if actions and not normalized.get("route_steps"):
            normalized["route_steps"] = actions
        normalized["preconditions"] = self._normalize_precondition_list(normalized.get("preconditions"))
        normalized["route_steps"] = self._normalize_backfill_route_step_list(normalized.get("route_steps"))
        normalized["fallback_steps"] = self._normalize_backfill_route_step_list(normalized.get("fallback_steps"))
        if not isinstance(normalized.get("expected_outcomes"), list) and isinstance(normalized.get("expected_results"), list):
            normalized["expected_outcomes"] = self._normalize_string_list(normalized.pop("expected_results"))
        else:
            normalized["expected_outcomes"] = self._normalize_string_list(normalized.get("expected_outcomes"))
        normalized["branch_rules"] = [self._normalize_branch_rule_item(entry) for entry in self._normalize_string_list(normalized.get("branch_rules"))] if isinstance(normalized.get("branch_rules"), list) else []
        normalized.setdefault("branch_rules", [])
        return normalized

    def _normalize_backfill_route_step_list(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [self._normalize_backfill_route_step_item(entry) for entry in value if entry is not None]

    def _normalize_backfill_route_step_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"kind": "click", "action": text, "notes": []} if text else item
        normalized = dict(item)
        normalized.pop("order", None)
        if "description" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("description")
        if "detail" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("detail")
        if "step_id" in normalized and normalized["step_id"] is not None:
            normalized["step_id"] = str(normalized["step_id"])
        normalized["kind"] = self._normalize_backfill_route_step_kind(normalized.get("kind"), normalized)
        if "action" not in normalized:
            normalized["action"] = normalized.get("text") or normalized.get("name")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_backfill_test_level(self, value):
        text = str(value).strip().lower()
        mapping = {
            "unit": "unit",
            "api": "api",
            "ui": "ui",
            "integration": "integration",
            "e2e": "e2e",
            "system": "integration",
            "interface": "api",
        }
        return mapping.get(text, "ui" if text else "ui")

    def _normalize_backfill_test_type(self, value):
        text = str(value).strip().lower()
        mapping = {
            "positive": "positive",
            "negative": "negative",
            "boundary": "boundary",
            "compatibility": "compatibility",
            "regression": "regression",
            "functional": "positive",
            "abnormal": "negative",
            "exception": "negative",
        }
        return mapping.get(text, "positive" if text else "positive")

    def _normalize_backfill_step_kind(self, value, item):
        text = str(value).strip().lower()
        mapping = {
            "navigate": "click",
            "navigation": "navigate",
            "click": "click",
            "interaction": "click",
            "confirm": "confirm",
            "verification": "assert",
            "assert": "assert",
            "retry": "retry",
            "wait": "wait",
        }
        if text in mapping:
            return mapping[text]
        if item.get("expected") is not None:
            return "assert"
        return "click" if item.get("action") else "navigate"

    def _normalize_backfill_route_step_kind(self, value, item):
        text = str(value).strip().lower()
        mapping = {
            "navigate": "navigate",
            "navigation": "navigate",
            "click": "click",
            "interaction": "click",
            "confirm": "confirm",
            "verification": "assert",
            "assert": "assert",
            "retry": "retry",
            "wait": "wait",
        }
        if text in mapping:
            return mapping[text]
        if item.get("expected") is not None:
            return "assert"
        return "click" if item.get("action") else "navigate"

    def _stringify_value(self, value) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, (int, float, bool)):
            return str(value)
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _normalize_prefixed_id(value: str, old_prefix: str, new_prefix: str) -> str:
        text = str(value).strip()
        match = re.match(rf"^{re.escape(old_prefix)}[-_]?(\d+)$", text, re.IGNORECASE)
        if match:
            return f"{new_prefix}-{int(match.group(1)):03d}"
        match = re.match(rf"^{re.escape(new_prefix)}[-_]?(\d+)$", text, re.IGNORECASE)
        if match:
            return f"{new_prefix}-{int(match.group(1)):03d}"
        return text

    def _normalize_route_step_list(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [self._normalize_route_step_item(entry) for entry in value if entry is not None]

    def _normalize_route_step_item(self, item):
        if not isinstance(item, dict):
            text = str(item).strip()
            return {"kind": "click", "action": text, "notes": []} if text else item
        normalized = dict(item)
        normalized.pop("order", None)
        if "description" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("description")
        if "detail" in normalized and "action" not in normalized:
            normalized["action"] = normalized.pop("detail")
        if "step_id" in normalized and normalized["step_id"] is not None:
            normalized["step_id"] = str(normalized["step_id"])
        if not normalized.get("kind"):
            normalized["kind"] = "click" if normalized.get("action") else "navigate"
        if "action" not in normalized:
            normalized["action"] = normalized.get("text") or normalized.get("name")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_string_list(self, value):
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value if item is not None and str(item).strip()]
        text = str(value).strip()
        return [text] if text else []

    def _sanitize_final_draft_document(self, document: dict) -> dict:
        if not isinstance(document, dict):
            return {}
        normalized = self._normalize_draft_document(document)
        sanitized: dict = {}
        sanitized["schema_version"] = "1.0"
        if isinstance(normalized.get("metadata"), dict):
            sanitized["metadata"] = self._sanitize_metadata(normalized["metadata"])
        for key in ("activity", "checkin", "time", "eligibility", "participation", "data_requirements"):
            value = normalized.get(key)
            if isinstance(value, dict):
                sanitized[key] = self._sanitize_simple_section(key, value)
        if isinstance(normalized.get("exception_rules"), list):
            sanitized["exception_rules"] = [self._sanitize_exception_rule(item) for item in normalized["exception_rules"] if isinstance(item, dict)]
        if isinstance(normalized.get("source_facts"), list):
            sanitized["source_facts"] = [self._sanitize_source_fact(item) for item in normalized["source_facts"] if isinstance(item, dict)]
        if isinstance(normalized.get("derived_logic"), list):
            sanitized["derived_logic"] = [self._sanitize_derived_logic(item) for item in normalized["derived_logic"] if isinstance(item, dict)]
        if isinstance(normalized.get("test_cases"), list):
            sanitized["test_cases"] = [self._sanitize_test_case(item) for item in normalized["test_cases"] if isinstance(item, dict)]
        if isinstance(normalized.get("atomic_action_plans"), list):
            sanitized["atomic_action_plans"] = [self._sanitize_atomic_action_plan(item) for item in normalized["atomic_action_plans"] if isinstance(item, dict)]
        return sanitized

    def _sanitize_metadata(self, metadata: dict) -> dict:
        allowed = {"project_id", "requirement_id", "source_type", "source_uri", "language", "generated_at", "schema_source"}
        return {key: metadata.get(key) for key in allowed if metadata.get(key) is not None}

    def _sanitize_simple_section(self, section: str, value: dict) -> dict:
        allowed_map = {
            "activity": {"name", "activity_type", "scope", "entry_point", "summary", "confidence"},
            "checkin": {"method", "trigger", "login_required", "device_required", "conditions"},
            "time": {"start", "end", "start_time", "end_time", "timezone", "recurrence", "window_desc"},
            "eligibility": {"user_scope", "account_status", "region", "level_requirement", "other_constraints"},
            "participation": {"mode", "times_limit", "repeatable", "notes"},
            "data_requirements": {"required_fields", "optional_fields", "source_systems", "validation_notes"},
        }
        allowed = allowed_map.get(section, set())
        return {key: value.get(key) for key in allowed if key in value and value.get(key) is not None}

    def _sanitize_exception_rule(self, item: dict) -> dict:
        allowed = {"rule", "condition", "effect", "priority"}
        sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
        if "rule" not in sanitized:
            sanitized["rule"] = item.get("action") or item.get("name") or item.get("description") or item.get("condition") or "Auto-filled rule"
        if "effect" not in sanitized:
            sanitized["effect"] = item.get("action") or item.get("description") or item.get("rule") or "Auto-filled effect"
        return sanitized

    def _sanitize_source_fact(self, item: dict) -> dict:
        allowed = {"fact_id", "fact_type", "text", "evidence", "confidence"}
        sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
        if isinstance(sanitized.get("fact_id"), str):
            sanitized["fact_id"] = self._normalize_prefixed_id(sanitized["fact_id"], "SF", "F")
        return sanitized

    def _sanitize_derived_logic(self, item: dict) -> dict:
        allowed = {"logic_id", "logic_type", "name", "source_fact_ids", "preconditions", "rules", "state_changes", "exceptions", "confidence"}
        sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
        if isinstance(sanitized.get("logic_id"), str):
            sanitized["logic_id"] = self._normalize_prefixed_id(sanitized["logic_id"], "DL", "L")
        if isinstance(sanitized.get("source_fact_ids"), list):
            sanitized["source_fact_ids"] = [self._normalize_prefixed_id(str(item), "SF", "F") for item in sanitized["source_fact_ids"] if item is not None]
        if isinstance(sanitized.get("rules"), list):
            sanitized["rules"] = [self._normalize_rule_item(item) for item in sanitized["rules"] if isinstance(item, dict)]
        if isinstance(sanitized.get("state_changes"), list):
            sanitized["state_changes"] = [self._normalize_state_change_item(item) for item in sanitized["state_changes"] if isinstance(item, dict)]
        if isinstance(sanitized.get("exceptions"), list):
            sanitized["exceptions"] = [self._stringify_value(item) for item in sanitized["exceptions"] if item is not None]
        return sanitized

    def _sanitize_test_case(self, item: dict) -> dict:
        allowed = {"case_id", "title", "test_level", "priority", "type", "linked_logic_ids", "preconditions", "test_data", "steps", "assertions", "postconditions", "tags", "expected", "confidence"}
        sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
        if isinstance(sanitized.get("case_id"), str):
            sanitized["case_id"] = self._normalize_prefixed_id(sanitized["case_id"], "TC", "TC")
        if isinstance(sanitized.get("linked_logic_ids"), list):
            sanitized["linked_logic_ids"] = [self._normalize_prefixed_id(str(item), "DL", "L") for item in sanitized["linked_logic_ids"] if item is not None]
        if "preconditions" in sanitized:
            sanitized["preconditions"] = self._normalize_precondition_list(sanitized["preconditions"])
        if "steps" in sanitized:
            sanitized["steps"] = self._normalize_test_step_list(sanitized["steps"])
        if "test_data" in sanitized:
            sanitized["test_data"] = [self._normalize_test_data_item(entry) for entry in sanitized["test_data"] if entry is not None]
        if "assertions" in sanitized:
            sanitized["assertions"] = [self._normalize_test_assertion_item(entry) for entry in sanitized["assertions"] if entry is not None]
        if "postconditions" in sanitized and not isinstance(sanitized["postconditions"], list):
            sanitized["postconditions"] = self._normalize_string_list(sanitized["postconditions"])
        if "tags" in sanitized and not isinstance(sanitized["tags"], list):
            sanitized["tags"] = self._normalize_string_list(sanitized["tags"])
        if "expected" in sanitized and not isinstance(sanitized["expected"], str):
            sanitized["expected"] = self._stringify_value(sanitized["expected"])
        return sanitized

    def _sanitize_atomic_action_plan(self, item: dict) -> dict:
        allowed = {"plan_id", "case_id", "title", "start_state", "entry_point", "preconditions", "route_steps", "branch_rules", "fallback_steps", "expected_outcomes", "confidence"}
        sanitized = {key: item.get(key) for key in allowed if item.get(key) is not None}
        if isinstance(sanitized.get("plan_id"), str):
            sanitized["plan_id"] = self._normalize_prefixed_id(sanitized["plan_id"], "AAP", "AP")
        if isinstance(sanitized.get("case_id"), str):
            sanitized["case_id"] = self._normalize_prefixed_id(sanitized["case_id"], "TC", "TC")
        if "preconditions" in sanitized:
            sanitized["preconditions"] = self._normalize_precondition_list(sanitized["preconditions"])
        if "route_steps" in sanitized:
            sanitized["route_steps"] = self._normalize_route_step_list(sanitized["route_steps"])
        if "fallback_steps" in sanitized:
            sanitized["fallback_steps"] = self._normalize_route_step_list(sanitized["fallback_steps"])
        if "branch_rules" in sanitized and isinstance(sanitized["branch_rules"], list):
            sanitized["branch_rules"] = [self._normalize_branch_rule_item(item) for item in sanitized["branch_rules"] if isinstance(item, dict)]
        if "expected_outcomes" in sanitized and not isinstance(sanitized["expected_outcomes"], list):
            sanitized["expected_outcomes"] = self._normalize_string_list(sanitized["expected_outcomes"])
        return sanitized

    def _build_requirement_template(self) -> dict:
        return self._template_for_model(RequirementDraft)

    def _template_for_model(self, model_cls) -> dict:
        template = {}
        for name, field in model_cls.model_fields.items():
            alias = field.alias or name
            template[alias] = self._template_for_field(field.annotation, field)
        return template

    def _template_for_field(self, annotation, field):
        origin = get_origin(annotation)
        args = get_args(annotation)
        if origin is list:
            return []
        if origin is dict:
            return {}
        nested = self._extract_model_class(annotation)
        if nested is not None:
            return self._template_for_model(nested)
        default = field.default
        if default is not None:
            return default
        if field.default_factory is not None:
            try:
                return field.default_factory()
            except TypeError:
                return None
        return None

    def _extract_model_class(self, annotation):
        origin = get_origin(annotation)
        if origin is None:
            return annotation if isinstance(annotation, type) and issubclass(annotation, BaseModel) else None
        for arg in get_args(annotation):
            if isinstance(arg, type) and issubclass(arg, BaseModel):
                return arg
        return None

    def _merge_document_template(self, base: dict, overlay: dict) -> dict:
        if not isinstance(base, dict):
            return overlay if isinstance(overlay, dict) else {}
        result = dict(base)
        if not isinstance(overlay, dict):
            return result
        for key, value in overlay.items():
            if key not in result:
                result[key] = value
                continue
            if isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_document_template(result[key], value)
            elif isinstance(result[key], list) and isinstance(value, list):
                if result[key] and isinstance(result[key][0], dict):
                    result[key] = [self._merge_document_template(result[key][0], item) if isinstance(item, dict) else item for item in value]
                else:
                    result[key] = value
            elif value is not None:
                result[key] = value
        return result

    def _coerce_suggestion_to_draft(
        self,
        current_payload: dict,
        suggested_payload: dict,
        *,
        skill_name: str,
        strictness: str,
        scope: str,
        include_test_cases: bool,
        include_logic: bool,
    ) -> dict:
        candidate = suggested_payload if isinstance(suggested_payload, dict) else {}
        candidate = dict(candidate)
        candidate.setdefault("schema_version", "draft")
        candidate["metadata"] = self._fill_metadata(candidate.get("metadata"), skill_name)
        if not include_logic:
            candidate["derived_logic"] = []
        if not include_test_cases:
            candidate["test_cases"] = []
        candidate = self._fill_ids_and_defaults(candidate, strictness=strictness)
        if scope == "requirement":
            candidate["test_cases"] = candidate.get("test_cases", [])
        return candidate

    @staticmethod
    def _looks_like_draft_payload(payload: dict) -> bool:
        if not isinstance(payload, dict):
            return False
        draft_keys = {
            "schema_version",
            "metadata",
            "activity",
            "checkin",
            "time",
            "eligibility",
            "participation",
            "exception_rules",
            "data_requirements",
            "source_facts",
            "derived_logic",
            "test_cases",
            "atomic_action_plans",
        }
        return any(key in payload for key in draft_keys)

    def _diff_documents(self, current: dict, suggested: dict) -> list[dict]:
        diffs: list[dict] = []

        def walk(path: str, left, right):
            if isinstance(left, dict) and isinstance(right, dict):
                keys = sorted(set(left) | set(right))
                for key in keys:
                    next_path = f"{path}.{key}" if path else key
                    if key not in left:
                        diffs.append(
                            {
                                "path": next_path,
                                "change_type": "added",
                                "current": None,
                                "suggested": right[key],
                                "label": "added",
                            }
                        )
                    elif key not in right:
                        diffs.append(
                            {
                                "path": next_path,
                                "change_type": "removed",
                                "current": left[key],
                                "suggested": None,
                                "label": "removed",
                            }
                        )
                    else:
                        walk(next_path, left[key], right[key])
                return
            if isinstance(left, list) and isinstance(right, list):
                if len(left) != len(right):
                    diffs.append(
                        {
                            "path": path,
                            "change_type": "updated",
                            "current": left,
                            "suggested": right,
                            "label": "updated",
                        }
                    )
                    return
                for idx, (l_item, r_item) in enumerate(zip(left, right)):
                    walk(f"{path}[{idx}]", l_item, r_item)
                return
            if left != right:
                change_type = "added" if left in (None, "", [], {}) and right not in (None, "", [], {}) else "updated"
                diffs.append(
                    {
                        "path": path,
                        "change_type": change_type,
                        "current": left,
                        "suggested": right,
                        "label": change_type,
                    }
                )

        walk("", current, suggested)
        return diffs

    def _remaining_gaps_from_document(self, document: dict) -> list[dict]:
        gaps = []
        metadata = document.get("metadata") if isinstance(document, dict) else None
        if not isinstance(metadata, dict):
            gaps.append({"path": "metadata", "severity": "high", "reason": "metadata missing"})
        else:
            for key in ["project_id", "requirement_id", "source_type", "source_uri", "language", "generated_at"]:
                if not metadata.get(key):
                    gaps.append({"path": f"metadata.{key}", "severity": "medium", "reason": f"{key} missing"})
        if not document.get("source_facts"):
            gaps.append({"path": "source_facts", "severity": "high", "reason": "source facts missing"})
        if not document.get("derived_logic"):
            gaps.append({"path": "derived_logic", "severity": "medium", "reason": "derived logic missing"})
        if not document.get("test_cases"):
            gaps.append({"path": "test_cases", "severity": "medium", "reason": "test cases missing"})
        return gaps

    def _suggestion_confidence(self, diff_summary, remaining_gaps, current, suggested) -> float:
        base = 0.9
        base -= min(0.4, len([d for d in diff_summary if d.get("change_type") in {"added", "updated", "removed"}]) * 0.03)
        base -= min(0.4, len(remaining_gaps) * 0.05)
        if not current:
            base -= 0.1
        if not suggested:
            base = 0.0
        return max(0.0, round(base, 2))

    def _suggestion_notes(self, scope, strictness, include_test_cases, include_logic, remaining_gaps) -> list[str]:
        notes = [f"scope={scope}", f"strictness={strictness}"]
        if not include_test_cases:
            notes.append("test cases were skipped")
        if not include_logic:
            notes.append("derived logic was skipped")
        if remaining_gaps:
            notes.append(f"remaining gaps: {len(remaining_gaps)}")
        return notes

    @staticmethod
    def _suggestion_needs_required_sections(document: dict, *, include_test_cases: bool, include_logic: bool) -> bool:
        if not isinstance(document, dict):
            return True
        if include_test_cases and not document.get("test_cases"):
            return True
        if include_logic and not document.get("atomic_action_plans"):
            return True
        return False

__all__ = ["StructuringEngine"]

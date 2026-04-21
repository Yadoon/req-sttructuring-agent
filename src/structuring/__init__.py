"""Structured requirement orchestration."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from loguru import logger
from pydantic import BaseModel

from structuring.agents import ExtractorAgent
from structuring.llm_client import LLMJSONTrace
from structuring.prompt import (
    build_extraction_prompt,
    build_refine_prompt,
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
            extracted, _ = self._extract_requirement(context)
            return extracted.document, "generic", extracted

        skill_name = skill["skill"]
        logger.info(f"Matched skill: {skill_name}")
        similar = self._retriever.search(user_input, activity_type=skill_name)
        context = self._build_context(skill_name, skill, user_input, similar)
        extracted, _ = self._extract_requirement(context)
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
        messages = build_suggestion_prompt(
            current_payload,
            scope=scope,
            strictness=strictness,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
            session_id=getattr(context, "session_id", None),
            current_stage=getattr(context, "stage", None),
            skill_name=skill_name,
        )
        trace = self._extract_json_trace(messages)
        normalized = self._normalize_suggestion_payload(
            current_payload,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
            scope=scope,
            strictness=strictness,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
            skill_name=skill_name,
        )
        suggested_payload = normalized["suggested_document"]
        diff_summary = self._diff_documents(current_payload, suggested_payload)
        remaining_gaps = self._remaining_gaps_from_document(suggested_payload)
        confidence = self._suggestion_confidence(diff_summary, remaining_gaps, current_payload, suggested_payload)
        suggestion_id = f"sug_{uuid4().hex[:12]}"
        suggestion_payload = {
            "suggestion_id": suggestion_id,
            "scope": scope,
            "strictness": strictness,
            "status": normalized.get("status", "suggested"),
            "current_document": current_payload,
            "suggested_document": suggested_payload,
            "diff_summary": diff_summary,
            "remaining_gaps": remaining_gaps,
            "confidence": confidence,
            "notes": self._suggestion_notes(scope, strictness, include_test_cases, include_logic, remaining_gaps),
            "assumptions": normalized.get("assumptions", []),
            "created_at": datetime.now(timezone.utc).astimezone().isoformat(),
            "llm_raw_response": trace.raw_response,
            "llm_parse_error": trace.parse_error,
        }
        if not hasattr(context, "suggestion_cache") or getattr(context, "suggestion_cache", None) is None:
            context.suggestion_cache = {}
        context.suggestion_cache[suggestion_id] = suggestion_payload
        context.latest_suggestion_id = suggestion_id
        context.latest_suggestion = suggestion_payload
        return {
            "session_id": getattr(context, "session_id", None),
            "status": suggestion_payload["status"] if suggested_payload else "empty",
            "current_stage": getattr(context, "stage", "start"),
            "current_document": current_payload or None,
            "suggested_document": suggested_payload or None,
            "diff_summary": diff_summary,
            "remaining_gaps": remaining_gaps,
            "confidence": confidence,
            "notes": suggestion_payload["notes"],
            "needs_confirmation": True,
            "suggestion_id": suggestion_id,
            "llm_raw_response": trace.raw_response,
            "llm_parse_error": trace.parse_error,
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
        merged = merge_requirement_draft(current_document, suggested_document)
        context.document = merged
        if hasattr(session, "document"):
            session.document = merged
        if hasattr(session, "_coordinator"):
            session._coordinator.context.document = merged
            session._coordinator.context.latest_suggestion_id = suggestion_id
            session._coordinator.context.latest_suggestion = None
        diff_summary = self._diff_documents(current_payload, self._document_to_payload(merged))
        pending_items = []
        if hasattr(session, "_coordinator") and getattr(session._coordinator, "_skill_manager", None) is not None:
            pending_items = session._coordinator._derive_pending_items(
                context.skill_name or "generic",
                merged,
                [],
            )
        return {
            "session_id": getattr(context, "session_id", None),
            "status": "applied",
            "current_stage": getattr(context, "stage", "start"),
            "document": self._document_to_payload(merged),
            "diff_summary": diff_summary,
            "pending_items": [item.model_dump() for item in pending_items],
            "notes": [f"applied suggestion {suggestion_id}"] if suggestion_id else [],
            "llm_raw_response": None,
            "llm_parse_error": None,
        }

    def _normalize_suggestion_payload(
        self,
        current_payload: dict,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
        scope: str = "all",
        strictness: str = "balanced",
        include_test_cases: bool = True,
        include_logic: bool = True,
        skill_name: str = "generic",
    ) -> dict:
        payload = payload if isinstance(payload, dict) else {}
        notes = [str(note) for note in payload.get("notes", []) if note is not None]
        assumptions = [str(item) for item in payload.get("assumptions", []) if item is not None]
        remaining_gaps = payload.get("remaining_gaps", [])
        if not isinstance(remaining_gaps, list):
            remaining_gaps = []

        suggested_document = payload.get("suggested_document")
        if suggested_document is None:
            suggested_document = payload.get("document")
        if suggested_document is None:
            suggested_document = current_payload
        if hasattr(suggested_document, "model_dump"):
            suggested_document = suggested_document.model_dump(exclude_none=True)
        if not isinstance(suggested_document, dict):
            suggested_document = current_payload
        if not self._looks_like_draft_payload(suggested_document):
            suggested_document = current_payload
        suggested_document = self._normalize_draft_like_payload(suggested_document)
        suggested_document = self._coerce_suggestion_to_draft(
            current_payload,
            suggested_document,
            skill_name=skill_name,
            strictness=strictness,
            scope=scope,
            include_test_cases=include_test_cases,
            include_logic=include_logic,
        )

        status = "suggested"
        if parse_error:
            notes.append(f"LLM parse error: {parse_error}")

        if not notes:
            notes = self._suggestion_notes(scope, strictness, include_test_cases, include_logic, remaining_gaps)

        if not remaining_gaps:
            remaining_gaps = self._remaining_gaps_from_document(suggested_document)

        return {
            "status": status,
            "suggested_document": suggested_document,
            "remaining_gaps": remaining_gaps,
            "notes": notes,
            "assumptions": assumptions,
            "raw_response": raw_response,
            "parse_error": parse_error,
        }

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
            return item
        key_map = {"id": "case_id", "caseId": "case_id", "scenario": "title"}
        normalized = {key_map.get(k, k): v for k, v in item.items()}
        if isinstance(normalized.get("preconditions"), list):
            normalized["preconditions"] = [self._normalize_precondition_item(entry) for entry in normalized["preconditions"]]
        if isinstance(normalized.get("steps"), list):
            normalized["steps"] = [self._normalize_test_step_item(entry) for entry in normalized["steps"]]
        if isinstance(normalized.get("assertions"), list):
            normalized["assertions"] = [self._normalize_test_assertion_item(entry) for entry in normalized["assertions"]]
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

    def _normalize_precondition_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        if normalized.get("kind") == "state":
            normalized["kind"] = "account_state"
        normalized.setdefault("scope", "test_case")
        normalized.setdefault("must_be_true", True)
        normalized.setdefault("blocking", True)
        normalized.setdefault("priority", "high")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_test_step_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        if not normalized.get("kind"):
            normalized["kind"] = "assert" if normalized.get("expected") is not None else "click"
        normalized.setdefault("scope", "test_case")
        normalized.setdefault("must_be_true", True)
        normalized.setdefault("blocking", True)
        normalized.setdefault("priority", "high")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_test_assertion_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        if not normalized.get("kind"):
            normalized["kind"] = "state"
        normalized.setdefault("scope", "test_case")
        normalized.setdefault("notes", [])
        return normalized

    def _normalize_test_data_item(self, item):
        if not isinstance(item, dict):
            return item
        normalized = dict(item)
        normalized.setdefault("value", None)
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
        base.setdefault("project_id", "demo")
        base.setdefault("requirement_id", f"REQ-{uuid4().hex[:8].upper()}")
        base.setdefault("source_type", "ai_suggested")
        base.setdefault("source_uri", "")
        base.setdefault("language", "zh-CN")
        base.setdefault("generated_at", now)
        base.setdefault("schema_source", f"suggest_final:{skill_name}")
        return base

    def _fill_ids_and_defaults(self, payload: dict, *, strictness: str) -> dict:
        result = dict(payload)
        source_facts = []
        for idx, item in enumerate(result.get("source_facts", []) or [], 1):
            if not isinstance(item, dict):
                continue
            normalized = dict(item)
            normalized.setdefault("fact_id", f"F-{idx:03d}")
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
            normalized.setdefault("logic_id", f"L-{idx:03d}")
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
            normalized.setdefault("case_id", f"TC-{idx:03d}")
            normalized.setdefault("title", normalized.get("scenario") or normalized.get("name") or "Auto-filled test case")
            normalized.setdefault("test_level", "ui")
            normalized.setdefault("priority", "P1")
            normalized.setdefault("type", "positive")
            normalized.setdefault("confidence", 0.6 if strictness != "strict" else 0.75)
            test_cases.append(normalized)
        result["test_cases"] = test_cases

        return result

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
        return normalized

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
        base = current_payload if isinstance(current_payload, dict) else {}
        candidate = suggested_payload if isinstance(suggested_payload, dict) else {}
        candidate = dict(candidate)
        candidate.pop("atomic_action_plans", None)
        candidate.pop("exception_rules", None)
        try:
            merged = merge_requirement_draft(base, candidate).model_dump(exclude_none=True)
        except Exception:
            merged = dict(base)
        merged.setdefault("schema_version", "draft")
        merged["metadata"] = self._fill_metadata(merged.get("metadata"), skill_name)
        if not include_logic:
            merged["derived_logic"] = []
        if not include_test_cases:
            merged["test_cases"] = []
        merged = self._fill_ids_and_defaults(merged, strictness=strictness)
        if scope == "requirement":
            merged["test_cases"] = merged.get("test_cases", [])
        return merged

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
                        diffs.append({"path": next_path, "change_type": "added", "source": "model", "after": right[key]})
                    elif key not in right:
                        diffs.append({"path": next_path, "change_type": "removed", "source": "system", "before": left[key]})
                    else:
                        walk(next_path, left[key], right[key])
                return
            if isinstance(left, list) and isinstance(right, list):
                if len(left) != len(right):
                    diffs.append({"path": path, "change_type": "updated", "source": "model", "before": left, "after": right})
                    return
                for idx, (l_item, r_item) in enumerate(zip(left, right)):
                    walk(f"{path}[{idx}]", l_item, r_item)
                return
            if left != right:
                change_type = "filled" if left in (None, "", [], {}) and right not in (None, "", [], {}) else "updated"
                diffs.append({"path": path, "change_type": change_type, "source": "model", "before": left, "after": right})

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


__all__ = ["StructuringEngine"]

"""Structured requirement orchestration."""

from __future__ import annotations

from loguru import logger

from structuring.prompt import (
    build_extraction_prompt,
    build_extraction_tool_spec,
    build_question_plan_prompt,
    build_refine_prompt,
    build_validation_prompt,
)
from structuring.protocol import (
    ConversationTurn,
    ExtractionResult,
    MissingField,
    PromptContext,
    QuestionPlan,
    RequirementDocument,
    ValidationResult,
)
from structuring.llm_client import LLMJSONTrace


class StructuringEngine:
    def __init__(self, skill_manager, retriever, ai_client, config: dict | None = None):
        self._skills = skill_manager
        self._retriever = retriever
        self._ai = ai_client
        cfg = config or {}
        self._max_rounds = cfg.get("max_rounds", 5)

    def process(self, user_input: str) -> dict:
        matched = self._skills.match(user_input)
        if not matched:
            logger.info("No direct skill match, fallback to LLM skill matching")
            matched = self._match_by_llm(user_input)
            if not matched:
                return {
                    "matched_skills": [],
                    "status": "no_skill_matched",
                    "message": "未识别到匹配的 skill",
                }

        matched.sort(key=lambda s: max(len(a) for a in s.get("aliases", [s["skill"]])), reverse=True)
        skill = matched[0]
        skill_name = skill["skill"]
        logger.info(f"Matched skill: {skill_name}")

        similar = self._retriever.search(user_input, activity_type=skill_name)
        context = self._build_context(skill_name, skill, user_input, similar)

        extracted, raw_fields = self._extract_requirement(context)
        missing = self._missing_fields_from_flat(skill_name, raw_fields)
        status = "complete" if not missing else "need_more_info"

        return {
            "matched_skills": [skill_name],
            "extracted_fields": raw_fields,
            "missing_fields": [self._to_legacy_missing(field) for field in missing],
            "similar_cases": similar,
            "structured_card": extracted.document.model_dump() if status == "complete" else None,
            "status": status,
        }

    def process_structured(self, user_input: str) -> tuple[RequirementDocument, str, ExtractionResult]:
        matched = self._skills.match(user_input)
        if not matched:
            logger.info("No direct skill match, fallback to LLM skill matching")
            matched = self._match_by_llm(user_input)
            if not matched:
                raise ValueError("No matching skill found")

        matched.sort(key=lambda s: max(len(a) for a in s.get("aliases", [s["skill"]])), reverse=True)
        skill = matched[0]
        skill_name = skill["skill"]
        logger.info(f"Matched skill: {skill_name}")

        similar = self._retriever.search(user_input, activity_type=skill_name)
        context = self._build_context(skill_name, skill, user_input, similar)

        extracted, _ = self._extract_requirement(context)
        return extracted.document, skill_name, extracted

    def refine(self, user_input: str, skill_name: str, extracted_so_far: dict) -> dict:
        skill = self._skills.get(skill_name)
        if not skill:
            return {
                "matched_skills": [skill_name],
                "status": "error",
                "message": f"Skill '{skill_name}' not found",
            }

        missing = self._skills.get_missing_fields(skill_name, extracted_so_far)
        context = self._build_context(skill_name, skill, user_input, [], missing)
        messages = build_refine_prompt(user_input, skill, extracted_so_far, missing)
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
        missing_after = self._missing_fields_from_flat(skill_name, merged)
        status = "complete" if not missing_after else "need_more_info"

        logger.info(
            f"refine merged={len(merged)} missing={len(missing_after)}"
        )

        return {
            "matched_skills": [skill_name],
            "extracted_fields": merged,
            "missing_fields": [self._to_legacy_missing(field) for field in missing_after],
            "similar_cases": [],
            "structured_card": extracted.document.model_dump() if status == "complete" else None,
            "status": status,
        }

    def refine_structured(self, user_input: str, skill_name: str, extracted_so_far: dict) -> ExtractionResult:
        skill = self._skills.get(skill_name)
        if not skill:
            raise ValueError(f"Skill '{skill_name}' not found")

        missing = self._skills.get_missing_fields(skill_name, extracted_so_far)
        context = self._build_context(skill_name, skill, user_input, [], missing)
        messages = build_refine_prompt(user_input, skill, extracted_so_far, missing)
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
        logger.info(f"refine merged={len(merged)}")
        return extracted

    def _build_context(
        self,
        skill_name: str,
        skill: dict,
        user_input: str,
        similar_cases: list[dict],
        missing_fields: list[dict] | None = None,
    ) -> PromptContext:
        missing = [self._to_missing_field(field) for field in (missing_fields or [])]
        return PromptContext(
            skill_name=skill_name,
            skill_spec=skill,
            current_document=None,
            missing_fields=missing,
            conversation_history=[ConversationTurn(role="user", content=user_input)],
            similar_cases=similar_cases,
        )

    def _extract_requirement(self, context: PromptContext) -> tuple[ExtractionResult, dict]:
        messages = build_extraction_prompt(context)
        trace = self._extract_structured_trace(messages)
        normalized = self._normalize_extraction_payload(
            context,
            trace.parsed if isinstance(trace.parsed, dict) else {},
            raw_response=trace.raw_response,
            parse_error=trace.parse_error,
        )
        result = ExtractionResult.model_validate(normalized)
        raw_fields = normalized.get("raw_fields", {})
        return result, raw_fields

    def _build_requirement_from_flat(self, context: PromptContext, payload: dict) -> tuple[ExtractionResult, dict]:
        normalized = self._normalize_extraction_payload(context, payload)
        return ExtractionResult.model_validate(normalized), normalized.get("raw_fields", {})

    def _normalize_extraction_payload(
        self,
        context: PromptContext,
        payload: dict,
        *,
        raw_response: str | None = None,
        parse_error: str | None = None,
    ) -> dict:
        payload = self._normalize_llm_keys(payload)
        raw_fields = payload.get("extracted_fields")
        if raw_fields is None:
            raw_fields = {k: v for k, v in payload.items() if k not in {"status", "missing_fields", "confidence", "notes"}}
        if not isinstance(raw_fields, dict):
            raw_fields = {}
        document = payload.get("document")
        if document is None:
            document = self._build_document_from_flat(context)
        missing_fields = payload.get("missing_fields", [])
        if not isinstance(missing_fields, list):
            missing_fields = []
        status = payload.get("status", "need_more_info")
        if parse_error:
            status = "invalid"
            missing_fields = missing_fields or ["model_output_unstructured"]
        notes = [str(note) for note in payload.get("notes", [])]
        if parse_error:
            notes.append(f"LLM parse error: {parse_error}")
        return {
            "status": status,
            "document": document,
            "missing_fields": [self._to_missing_field(field).model_dump() for field in missing_fields],
            "confidence": payload.get("confidence", 0.8),
            "notes": notes,
            "raw_fields": raw_fields,
            "raw_response": raw_response,
            "parse_error": parse_error,
        }

    def _normalize_llm_keys(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            return {}

        key_map = {
            "状态": "status",
            "文档": "document",
            "缺失字段": "missing_fields",
            "MissingFields": "missing_fields",
            "Missing Fields": "missing_fields",
            "置信度": "confidence",
            "备注": "notes",
            "原始字段": "extracted_fields",
            "抽取字段": "extracted_fields",
            "问题": "questions",
            "问题计划": "questions",
            "问题项": "questions",
            "suggested_question": "suggested_question",
            "suggestedQuestions": "suggested_question",
        }

        normalized = {}
        for key, value in payload.items():
            mapped = key_map.get(key, key)
            if mapped == "questions" and "questions" not in normalized:
                normalized["questions"] = value
                continue
            normalized[mapped] = value

        if isinstance(normalized.get("document"), dict):
            normalized["document"] = self._normalize_document_keys(normalized["document"])
        if isinstance(normalized.get("missing_fields"), list):
            normalized["missing_fields"] = [self._normalize_missing_item(item) for item in normalized["missing_fields"]]
        if isinstance(normalized.get("questions"), list):
            normalized["questions"] = [self._normalize_question_item(item) for item in normalized["questions"]]
        return normalized

    def _normalize_document_keys(self, document: dict) -> dict:
        if not isinstance(document, dict):
            return document
        key_map = {
            "schema版本": "schema_version",
            "元数据": "metadata",
            "事实": "source_facts",
            "逻辑": "derived_logic",
            "用例": "test_cases",
            "覆盖": "coverage",
            "审计": "audit",
        }
        normalized = {}
        for key, value in document.items():
            normalized[key_map.get(key, key)] = value
        return normalized

    def _normalize_missing_item(self, item):
        if isinstance(item, dict):
            key_map = {"路径": "path", "原因": "reason", "优先级": "priority", "名称": "name", "询问": "ask", "陷阱": "pitfall"}
            return {key_map.get(k, k): v for k, v in item.items()}
        return item

    def _normalize_question_item(self, item):
        if isinstance(item, dict):
            key_map = {"字段": "field", "问题": "question", "原因": "reason", "优先级": "priority"}
            return {key_map.get(k, k): v for k, v in item.items()}
        return item

    def _build_document_from_flat(self, context: PromptContext) -> dict:
        metadata = {
            "project_id": context.skill_spec.get("skill", context.skill_name),
            "requirement_id": "REQ-UNKNOWN",
            "source_type": "manual",
            "source_uri": "",
            "language": "zh-CN",
            "generated_at": "2026-04-13T00:00:00+08:00",
        }
        return {
            "schema_version": "1.0",
            "metadata": metadata,
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [],
            "coverage": None,
            "audit": None,
        }

    def _extract_json_trace(self, messages: list[dict]) -> LLMJSONTrace:
        if hasattr(self._ai, "extract_json_with_trace"):
            return self._ai.extract_json_with_trace(messages)
        payload = self._ai.extract_json(messages)
        if isinstance(payload, dict):
            return LLMJSONTrace(parsed=payload, raw_response="", parse_error=None)
        return LLMJSONTrace(parsed={}, raw_response="", parse_error="LLM output is not a JSON object")

    def _extract_structured_trace(self, messages: list[dict]) -> LLMJSONTrace:
        if hasattr(self._ai, "chat_with_tool"):
            tool_spec = build_extraction_tool_spec()
            return self._ai.chat_with_tool(
                messages,
                tool_name=tool_spec["name"],
                tool_description=tool_spec["description"],
                tool_parameters=tool_spec["parameters"],
            )
        return self._extract_json_trace(messages)

    def _missing_fields_from_flat(self, skill_name: str, extracted: dict) -> list[MissingField]:
        missing = self._skills.get_missing_fields(skill_name, extracted)
        return [self._to_missing_field(field) for field in missing]

    def _to_missing_field(self, field: dict | MissingField) -> MissingField:
        if isinstance(field, MissingField):
            return field
        if isinstance(field, str):
            return MissingField.model_validate(
                {
                    "path": field,
                    "reason": "Missing required field",
                    "priority": "medium",
                }
            )
        if "path" in field and "reason" in field:
            return MissingField.model_validate(field)
        if "field" in field and ("reason" in field or "suggested_question" in field or "ask" in field):
            return MissingField.model_validate(
                {
                    "path": field["field"],
                    "reason": field.get("reason") or field.get("suggested_question") or field.get("ask") or "Missing required field",
                    "priority": field.get("priority", "medium"),
                }
            )
        return MissingField.model_validate(
            {
                "path": field.get("path") or field.get("field") or field.get("name") or "unknown",
                "reason": field.get("reason")
                or field.get("ask")
                or field.get("suggested_question")
                or field.get("pitfall")
                or "Missing required field",
                "priority": "high" if field.get("required", False) else "medium",
            }
        )

    def _to_legacy_missing(self, field: dict | MissingField) -> dict:
        if isinstance(field, MissingField):
            return {
                "name": field.path,
                "required": field.priority == "high",
                "type": "string",
                "ask": field.reason,
                "pitfall": None,
            }
        return field

    def _match_by_llm(self, user_input: str) -> list[dict]:
        if not hasattr(self._ai, "chat"):
            return []
        skill_aliases = {name: skill.get("aliases", [name]) for name, skill in self._skills._skills.items()}
        prompt = (
            "请从下面的 skill 列表中选择最匹配的一个，若都不匹配则返回 null。\n"
            + "\n".join(f"- {name}: aliases={aliases}" for name, aliases in skill_aliases.items())
            + f"\n\n用户输入:\n{user_input}\n\n只返回 skill 名或 null。"
        )
        response = self._ai.chat([{"role": "user", "content": prompt}], temperature=0.1).strip()
        if response.lower() in ("null", "none", ""):
            return []
        matched = self._skills.get(response.replace('"', "").replace("'", ""))
        return [matched] if matched else []

    def _normalize_missing_item(self, item):  # type: ignore[override]
        if isinstance(item, dict):
            normalized = {
                {
                    "路径": "path",
                    "原因": "reason",
                    "优先级": "priority",
                    "path": "path",
                    "reason": "reason",
                    "priority": "priority",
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
            if "reason" not in normalized:
                normalized["reason"] = (
                    normalized.get("ask")
                    or normalized.get("suggested_question")
                    or normalized.get("pitfall")
                    or "Missing required field"
                )
            if "priority" not in normalized:
                normalized["priority"] = "high" if normalized.get("required", False) else "medium"
            return normalized
        return item


__all__ = ["StructuringEngine"]

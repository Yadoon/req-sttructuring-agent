"""FastAPI server for requirement structuring."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from api.conversation_structured import StructuredConversation
from api.errors import ConfirmationConflictError, LLMIncompleteOutputError
from api.models import (
    AnalyzeRequest,
    ApiResponse,
    AtomicActionPlanArtifactRow,
    ApplySuggestionRequest,
    BackfillTestCasesData,
    BackfillTestCasesRequest,
    EmptyActionRequest,
    ExportTestArtifactsRequest,
    GenerateTestPlansRequest,
    SessionCreateRequest,
    SessionMessageRequest,
    SuggestFinalRequest,
    TestArtifactsQueryData,
    TestCaseArtifactRow,
)
from api.session_persistence import load_all_sessions, save_session_payload, session_to_payload
from ingestion.indexer import create_client, get_collection
from retrieval import Retriever
from skills import SkillManager
from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.protocol import ExtractionResult


def load_config(path: str | None = None) -> dict:
    load_dotenv()
    config_path = Path(path) if path is not None else Path(__file__).resolve().parents[2] / "configs" / "config.yaml"
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")
    with open(config_path, encoding="utf-8") as f:
        text = f.read()

    def replace_env(match):
        return os.environ.get(match.group(1), "")

    text = re.sub(r"\$\{(\w+)\}", replace_env, text)
    return yaml.safe_load(text) or {}


config = load_config()
skill_manager = SkillManager(disabled_skills=config.get("skill_filter", {}).get("disabled", ["gift_pack", "activity"]))
vs_cfg = config.get("vector_store", {})
client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
retriever = Retriever(collection, config.get("retrieval", {}))
ai_client = LLMClient(config.get("ai", {}))
engine = StructuringEngine(skill_manager, retriever, ai_client, config.get("structuring", {}))
session_data_dir = Path(config.get("session_store", {}).get("persist_dir", "data/sessions"))

app = FastAPI(title="req-structuring-agent", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


session_store: dict[str, StructuredConversation] = {}
session_store.update(load_all_sessions(session_data_dir, engine, config.get("structuring", {}).get("max_rounds", 100)))


@app.exception_handler(ConfirmationConflictError)
def handle_confirmation_conflict(_, exc: ConfirmationConflictError):
    return JSONResponse(status_code=200, content={"code": _map_conflict_code(exc.code), "message": exc.message, "data": {"details": exc.details}})


@app.exception_handler(LLMIncompleteOutputError)
def handle_llm_incomplete_output(_, exc: LLMIncompleteOutputError):
    return JSONResponse(status_code=200, content={"code": API_LLM_INCOMPLETE_OUTPUT, "message": exc.message, "data": {"details": exc.details}})


@app.exception_handler(HTTPException)
def handle_http_exception(_, exc: HTTPException):
    if exc.status_code == 404:
        return JSONResponse(status_code=404, content={"detail": exc.detail})
    code = API_INVALID_ARGUMENT if exc.status_code == 400 else API_INTERNAL_ERROR
    return JSONResponse(status_code=200, content={"code": code, "message": str(exc.detail), "data": None})


API_OK = 0
API_INVALID_ARGUMENT = 1001
API_BUSINESS_RULE_VIOLATION = 1002
API_LLM_PARSE_ERROR = 1003
API_LLM_INCOMPLETE_OUTPUT = 1004
API_SUGGESTION_NOT_FOUND = 1005
API_SESSION_STATE_CONFLICT = 1006
API_DOCUMENT_NOT_CONFIRMABLE = 1007
API_RESOURCE_NOT_FOUND = 1008
API_INTERNAL_ERROR = 1500


def _ok(data: dict | list | str | None, *, code: int = API_OK, message: str = "ok") -> JSONResponse:
    return JSONResponse(status_code=200, content=jsonable_encoder({"code": code, "message": message, "data": data}))


def _error(code: int, message: str, data: dict | list | str | None = None) -> JSONResponse:
    return JSONResponse(status_code=200, content=jsonable_encoder({"code": code, "message": message, "data": data}))


@app.get("/health")
def health():
    return {"status": "ok", "skills": skill_manager.list_skills(), "db_docs": collection.count()}


@app.post("/analyze", response_model=ApiResponse)
def analyze(req: AnalyzeRequest):
    try:
        result = engine.refine(req.text, req.skill_name, req.extracted_so_far) if req.extracted_so_far and req.skill_name else engine.process(req.text)
        if result["status"] == "no_skill_matched":
            return _ok({
                "legacy": True,
                "status": "no_skill_matched",
                "message": result.get("message", "鏈瘑鍒埌娲诲姩绫诲瀷锛岃鎻忚堪鏇村缁嗚妭"),
                "matched_skills": [],
                "extracted_fields": {},
                "pending_items": [],
                "similar_cases": [],
            })

        return _ok({
            "legacy": True,
            "status": result["status"],
            "message": "宸插畬鎴愮粨鏋勫寲" if result["status"] == "complete" else "璇疯ˉ鍏呮洿澶氫俊鎭?",
            "matched_skills": result.get("matched_skills", []),
            "extracted_fields": result.get("extracted_fields", {}),
            "pending_items": result.get("pending_items", []),
            "similar_cases": result.get("similar_cases", []),
            "structured_card": result.get("structured_card"),
        })
    except Exception as e:
        logger.error(f"API analyze error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/analyze_structured", response_model=ApiResponse)
def analyze_structured(req: AnalyzeRequest):
    try:
        if req.extracted_so_far and req.skill_name:
            extraction = engine.refine_structured(req.text, req.skill_name, req.extracted_so_far)
            return _ok({
                "status": extraction.status.value,
                "skill_name": req.skill_name,
                "document": extraction.document,
                "extraction": extraction,
                "message": _structured_message(extraction),
                "llm_raw_response": extraction.raw_response,
                "llm_parse_error": extraction.parse_error,
            })

        document, skill_name, extraction = engine.process_structured(req.text)
        return _ok({
            "status": extraction.status.value,
            "skill_name": skill_name,
            "document": document,
            "extraction": extraction,
            "message": _structured_message(extraction),
            "llm_raw_response": extraction.raw_response,
            "llm_parse_error": extraction.parse_error,
        })
    except ValueError as e:
        return _error(API_INVALID_ARGUMENT, str(e))
    except Exception as e:
        logger.error(f"API structured analyze error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions", response_model=ApiResponse)
def create_session(req: SessionCreateRequest):
    session_id = f"sess_{uuid4().hex[:12]}"
    convo = StructuredConversation(engine, config.get("structuring", {}).get("max_rounds", 100))
    session_store[session_id] = convo
    logger.info(
        "API create_session start: session_id={} text_len={}",
        session_id,
        len(req.text or ""),
    )
    try:
        payload = convo.handle_input(req.text)
    except ValueError as e:
        message = str(e)
        if "LLM tool output incomplete" in message and "missing required fields document" in message:
            logger.warning("API create_session incomplete LLM output: session_id={} error={}", session_id, message)
            raise LLMIncompleteOutputError(message, details={"session_id": session_id, "stage": "create_session"}) from e
        raise
    _persist_session(session_id, convo)
    logger.info(
        "API create_session complete: session_id={} status={} document_summary={} pending_items={} round={}",
        session_id,
        payload.get("state").value if hasattr(payload.get("state"), "value") else str(payload.get("state")),
        _document_summary(convo.document),
        len(convo._coordinator.context.pending_items),
        convo.round,
    )
    return _session_response(session_id, payload, convo)


@app.post("/sessions/{session_id}/messages", response_model=ApiResponse)
def send_session_message(session_id: str, req: SessionMessageRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    logger.info(
        "API send_session_message start: session_id={} text_len={} stage_before={} document_summary_before={} pending_items_before={}",
        session_id,
        len(req.text or ""),
        getattr(convo._coordinator.context, "stage", None),
        _document_summary(convo.document),
        len(convo._coordinator.context.pending_items),
    )
    try:
        payload = convo.handle_input(req.text)
    except ValueError as e:
        message = str(e)
        if "LLM tool output incomplete" in message and "missing required fields document" in message:
            logger.warning("API send_session_message incomplete LLM output: session_id={} error={}", session_id, message)
            raise LLMIncompleteOutputError(message, details={"session_id": session_id, "stage": "send_session_message"}) from e
        raise
    _persist_session(session_id, convo)
    logger.info(
        "API send_session_message complete: session_id={} status={} stage_after={} document_summary_after={} pending_items_after={} round_after={}",
        session_id,
        payload.get("state").value if hasattr(payload.get("state"), "value") else str(payload.get("state")),
        getattr(convo._coordinator.context, "stage", None),
        _document_summary(convo.document),
        len(convo._coordinator.context.pending_items),
        convo.round,
    )
    return _session_response(session_id, payload, convo)


@app.get("/sessions/{session_id}", response_model=ApiResponse)
def get_session(session_id: str):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/close", response_model=ApiResponse)
def close_session(session_id: str):
    convo = session_store.pop(session_id, None)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    coordinator = getattr(convo, "_coordinator", None)
    if coordinator is not None and hasattr(coordinator, "close"):
        coordinator.close()
    elif coordinator is not None:
        coordinator.context.archive_state = "closed"
        if hasattr(coordinator, "set_stage"):
            coordinator.set_stage("closed")
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, "status": "closed"})


@app.post("/sessions/{session_id}/confirm-requirement", response_model=ApiResponse)
def confirm_requirement(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.confirm_requirement()
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/reopen-requirement", response_model=ApiResponse)
def reopen_requirement(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.reopen_requirement()
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/confirm-test", response_model=ApiResponse)
def confirm_test(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.confirm_test()
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/reopen-test", response_model=ApiResponse)
def reopen_test(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.reopen_test()
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/archive", response_model=ApiResponse)
def archive_session(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.archive()
    _persist_session(session_id, convo)
    return _ok({"session_id": session_id, **_conversation_payload(convo)})


@app.post("/sessions/{session_id}/suggest-final", response_model=ApiResponse)
def suggest_final(session_id: str, req: SuggestFinalRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    payload = req or SuggestFinalRequest()
    logger.info(
        "API suggest_final start: session_id={} stage={} document_summary={} pending_items={} history={} legacy_draft={} scope={} strictness={} include_test_cases={} include_logic={}",
        session_id,
        getattr(convo._coordinator.context, "stage", None),
        _document_summary(convo.document),
        len(convo._coordinator.context.pending_items),
        len(convo._coordinator.context.conversation_history),
        getattr(convo._coordinator.context, "restored_from_legacy_draft", False),
        payload.scope,
        payload.strictness,
        payload.include_test_cases,
        payload.include_logic,
    )
    try:
        result = engine.suggest_final(
            session=convo,
            scope=payload.scope,
            strictness=payload.strictness,
            include_test_cases=payload.include_test_cases,
            include_logic=payload.include_logic,
        )
        return _ok({
            "session_id": session_id,
            "status": result.get("status", "suggested"),
            "current_stage": result.get("current_stage", _conversation_payload(convo)["status"]),
            "current_document": result.get("current_document"),
            "suggested_document": result.get("suggested_document"),
            "diff_summary": result.get("diff_summary", []),
            "remaining_gaps": result.get("remaining_gaps", []),
            "confidence": result.get("confidence"),
            "notes": result.get("notes", []),
            "needs_confirmation": result.get("needs_confirmation", True),
            "suggestion_id": result.get("suggestion_id"),
            "latest_suggestion_id": result.get("suggestion_id"),
            "latest_suggestion": convo._coordinator.context.latest_suggestion,
            "llm_raw_response": result.get("llm_raw_response"),
            "llm_parse_error": result.get("llm_parse_error"),
        })
        logger.info(
            "API suggest_final complete: session_id={} suggestion_id={} current_document_summary={} suggested_document_summary={}",
            session_id,
            result.get("suggestion_id"),
            _document_summary(result.get("current_document")),
            _document_summary(result.get("suggested_document")),
        )
    except Exception as e:
        logger.error(f"API suggest-final error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions/{session_id}/apply-suggestion", response_model=ApiResponse)
def apply_suggestion(session_id: str, req: ApplySuggestionRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if req.suggested_document is None and req.suggestion_id is None:
        raise HTTPException(status_code=400, detail="suggested_document or suggestion_id is required")
    logger.info(
        "API apply_suggestion start: session_id={} stage={} document_summary={} suggestion_id_present={} suggested_document_present={}",
        session_id,
        getattr(convo._coordinator.context, "stage", None),
        _document_summary(convo.document),
        req.suggestion_id is not None,
        req.suggested_document is not None,
    )

    try:
        result = engine.apply_suggestion(
            session=convo,
            suggested_document=req.suggested_document,
            suggestion_id=req.suggestion_id,
        )
        _persist_session(session_id, convo)
        return _ok({
            "session_id": session_id,
            "status": result.get("status", "applied"),
            "current_stage": result.get("current_stage", _conversation_payload(convo)["status"]),
            "document": result.get("document"),
            "diff_summary": result.get("diff_summary", []),
            "pending_items": result.get("pending_items", []),
            "notes": result.get("notes", []),
            "llm_raw_response": result.get("llm_raw_response"),
            "llm_parse_error": result.get("llm_parse_error"),
        })
        logger.info(
            "API apply_suggestion complete: session_id={} status={} stage_after={} document_summary_after={}",
            session_id,
            result.get("status"),
            result.get("current_stage"),
            _document_summary(result.get("document")),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("API apply-suggestion error")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/sessions/{session_id}/test-artifacts", response_model=ApiResponse)
def get_test_artifacts(session_id: str):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    document = convo.document
    payload = document.model_dump(exclude_none=True) if hasattr(document, "model_dump") else {}
    plans = [item for item in (payload.get("atomic_action_plans") or []) if isinstance(item, dict)]
    plan_by_case_id = {str(plan.get("case_id")): plan for plan in plans if plan.get("case_id")}
    test_cases = []
    for case in payload.get("test_cases") or []:
        if not isinstance(case, dict):
            continue
        plan = plan_by_case_id.get(str(case.get("case_id")))
        test_cases.append(
            {
                "case_id": case.get("case_id"),
                "title": case.get("title"),
                "test_level": case.get("test_level"),
                "priority": case.get("priority"),
                "type": case.get("type"),
                "plan_present": plan is not None,
                "plan_id": plan.get("plan_id") if plan else None,
                "plan_title": plan.get("title") if plan else None,
            }
        )
    return _ok({
        "session_id": session_id,
        "status": getattr(convo._coordinator.context, "stage", "start"),
        "document_summary": _document_summary(document),
        "test_cases": test_cases,
        "atomic_action_plans": plans,
    })


@app.post("/sessions/{session_id}/test-plans", response_model=ApiResponse)
def generate_test_plans(session_id: str, req: GenerateTestPlansRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if not req.case_ids:
        raise HTTPException(status_code=400, detail="case_ids is required")
    logger.info(
        "API generate_test_plans start: session_id={} stage={} case_ids={}",
        session_id,
        getattr(convo._coordinator.context, "stage", None),
        req.case_ids,
    )
    try:
        result = engine.generate_test_plans(session=convo, case_ids=req.case_ids)
        _persist_session(session_id, convo)
        return _ok({"session_id": session_id, **result})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("API generate_test_plans error")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions/{session_id}/test-artifacts/export", response_model=ApiResponse)
def export_test_artifacts(session_id: str, req: ExportTestArtifactsRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if not req.case_ids:
        raise HTTPException(status_code=400, detail="case_ids is required")
    logger.info(
        "API export_test_artifacts start: session_id={} stage={} case_ids={}",
        session_id,
        getattr(convo._coordinator.context, "stage", None),
        req.case_ids,
    )
    try:
        result = engine.export_test_artifacts(session=convo, case_ids=req.case_ids)
        return _ok({"session_id": session_id, **result})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("API export_test_artifacts error")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions/{session_id}/test-cases/backfill", response_model=ApiResponse)
def backfill_test_cases(session_id: str, req: BackfillTestCasesRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    logger.info(
        "API backfill_test_cases start: session_id={} stage={} count={} strictness={} include_logic={}",
        session_id,
        getattr(convo._coordinator.context, "stage", None),
        req.count,
        req.strictness,
        req.include_logic,
    )
    try:
        result = engine.backfill_test_cases(
            session=convo,
            count=req.count,
            strictness=req.strictness,
            include_logic=req.include_logic,
        )
        _persist_session(session_id, convo)
        return _ok({"session_id": session_id, **result})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("API backfill_test_cases error")
        raise HTTPException(status_code=500, detail=str(e))


def _persist_session(session_id: str, convo: StructuredConversation) -> None:
    payload = session_to_payload(session_id, convo)
    save_session_payload(session_data_dir / f"{session_id}.json", payload)


def _session_response(session_id: str, payload: dict, convo: StructuredConversation) -> JSONResponse:
    data = _conversation_payload(convo)
    data["status"] = payload.get("state").value if hasattr(payload.get("state"), "value") else str(payload.get("state"))
    data["message"] = payload.get("message")
    return _ok({"session_id": session_id, **data})


def _conversation_payload(convo: StructuredConversation) -> dict:
    context = getattr(getattr(convo, "_coordinator", None), "context", None)
    status = getattr(context, "stage", None) or (convo.state.value if hasattr(convo.state, "value") else str(convo.state))
    return {
        "status": status,
        "skill_name": convo._coordinator.context.skill_name,
        "round": convo.round,
        "max_rounds": getattr(convo, "_max_rounds", None),
        "message": None,
        "document": convo.document,
        "extraction": convo.extraction,
        "pending_items": list(convo._coordinator.context.pending_items),
        "history": list(convo._coordinator.context.conversation_history),
        "similar_cases": list(convo._coordinator.context.similar_cases),
        "llm_raw_response": getattr(convo, "llm_raw_response", None),
        "llm_parse_error": getattr(convo, "llm_parse_error", None),
        "latest_suggestion_id": getattr(context, "latest_suggestion_id", None),
        "latest_suggestion": getattr(context, "latest_suggestion", None),
    }


def _document_summary(document) -> dict:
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


def _structured_message(extraction: ExtractionResult | None) -> str | None:
    if extraction is None:
        return None
    if extraction.status.value == "invalid":
        parts = ["LLM output could not be parsed as valid JSON."]
        if extraction.parse_error:
            parts.append(f"parse_error: {extraction.parse_error}")
        return "\n".join(parts)
    return None


def _map_conflict_code(code: str) -> int:
    mapping = {
        'document_not_confirmable': API_DOCUMENT_NOT_CONFIRMABLE,
        'session_state_conflict': API_SESSION_STATE_CONFLICT,
        'invalid_argument': API_INVALID_ARGUMENT,
    }
    return mapping.get(code, API_BUSINESS_RULE_VIOLATION)




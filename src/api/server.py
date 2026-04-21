"""FastAPI server for requirement structuring."""

from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import uuid4

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field

from api.conversation_structured import StructuredConversation
from api.errors import ConfirmationConflictError
from api.session_persistence import load_all_sessions, save_session_payload, session_to_payload
from ingestion.indexer import create_client, get_collection
from retrieval import Retriever
from skills import SkillManager
from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.protocol import ExtractionResult, PendingItem, RequirementDocument, RequirementDraft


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
    return JSONResponse(status_code=409, content={"code": exc.code, "message": exc.message, "details": exc.details})


class AnalyzeRequest(BaseModel):
    text: str
    skill_name: str | None = None
    extracted_so_far: dict = Field(default_factory=dict)


class SessionCreateRequest(BaseModel):
    text: str
    skill_name: str | None = None


class SessionMessageRequest(BaseModel):
    text: str


class ErrorResponse(BaseModel):
    detail: str


class ConfirmationErrorResponse(BaseModel):
    code: str
    message: str
    details: list[dict] = Field(default_factory=list)


class SuccessResponse(BaseModel):
    legacy: bool = True
    status: str
    message: str
    matched_skills: list[str]
    extracted_fields: dict
    pending_items: list[PendingItem] = Field(default_factory=list)
    similar_cases: list[dict]
    structured_card: dict | None = None


class StructuredAnalyzeResponse(BaseModel):
    status: str
    skill_name: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    message: str | None = None
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class SessionResponse(BaseModel):
    session_id: str
    status: str
    skill_name: str | None = None
    round: int = 0
    max_rounds: int | None = None
    message: str | None = None
    document: RequirementDraft | RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    pending_items: list[PendingItem] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list)
    similar_cases: list[dict] = Field(default_factory=list)
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class SessionCloseResponse(BaseModel):
    session_id: str
    status: str


class SuggestFinalRequest(BaseModel):
    scope: str = "all"
    strictness: str = "balanced"
    include_test_cases: bool = True
    include_logic: bool = True


class SuggestFinalResponse(BaseModel):
    session_id: str
    status: str
    current_stage: str
    current_document: dict | None = None
    suggested_document: dict | None = None
    diff_summary: list[dict] = Field(default_factory=list)
    remaining_gaps: list[dict] = Field(default_factory=list)
    confidence: float | None = None
    notes: list[str] = Field(default_factory=list)
    needs_confirmation: bool = True
    suggestion_id: str | None = None
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class ApplySuggestionRequest(BaseModel):
    suggestion_id: str | None = None
    suggested_document: dict | None = None


class ApplySuggestionResponse(BaseModel):
    session_id: str
    status: str
    current_stage: str
    document: dict | None = None
    diff_summary: list[dict] = Field(default_factory=list)
    pending_items: list[PendingItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class EmptyActionRequest(BaseModel):
    pass


@app.get("/health")
def health():
    return {"status": "ok", "skills": skill_manager.list_skills(), "db_docs": collection.count()}


@app.post("/analyze", response_model=SuccessResponse)
def analyze(req: AnalyzeRequest):
    try:
        result = engine.refine(req.text, req.skill_name, req.extracted_so_far) if req.extracted_so_far and req.skill_name else engine.process(req.text)
        if result["status"] == "no_skill_matched":
            return SuccessResponse(
                legacy=True,
                status="no_skill_matched",
                message=result.get("message", "未识别到活动类型，请描述更多细节"),
                matched_skills=[],
                extracted_fields={},
                pending_items=[],
                similar_cases=[],
            )

        return SuccessResponse(
            legacy=True,
            status=result["status"],
            message="已完成结构化" if result["status"] == "complete" else "请补充更多信息",
            matched_skills=result.get("matched_skills", []),
            extracted_fields=result.get("extracted_fields", {}),
            pending_items=result.get("pending_items", []),
            similar_cases=result.get("similar_cases", []),
            structured_card=result.get("structured_card"),
        )
    except Exception as e:
        logger.error(f"API analyze error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/analyze_structured", response_model=StructuredAnalyzeResponse)
def analyze_structured(req: AnalyzeRequest):
    try:
        if req.extracted_so_far and req.skill_name:
            extraction = engine.refine_structured(req.text, req.skill_name, req.extracted_so_far)
            return StructuredAnalyzeResponse(
                status=extraction.status.value,
                skill_name=req.skill_name,
                document=extraction.document,
                extraction=extraction,
                message=_structured_message(extraction),
                llm_raw_response=extraction.raw_response,
                llm_parse_error=extraction.parse_error,
            )

        document, skill_name, extraction = engine.process_structured(req.text)
        return StructuredAnalyzeResponse(
            status=extraction.status.value,
            skill_name=skill_name,
            document=document,
            extraction=extraction,
            message=_structured_message(extraction),
            llm_raw_response=extraction.raw_response,
            llm_parse_error=extraction.parse_error,
        )
    except ValueError as e:
        return StructuredAnalyzeResponse(status="no_skill_matched", message=str(e))
    except Exception as e:
        logger.error(f"API structured analyze error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions", response_model=SessionResponse)
def create_session(req: SessionCreateRequest):
    session_id = f"sess_{uuid4().hex[:12]}"
    convo = StructuredConversation(engine, config.get("structuring", {}).get("max_rounds", 100))
    session_store[session_id] = convo
    payload = convo.handle_input(req.text)
    _persist_session(session_id, convo)
    return _session_response(session_id, payload, convo)


@app.post("/sessions/{session_id}/messages", response_model=SessionResponse)
def send_session_message(session_id: str, req: SessionMessageRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    payload = convo.handle_input(req.text)
    _persist_session(session_id, convo)
    return _session_response(session_id, payload, convo)


@app.get("/sessions/{session_id}", response_model=SessionResponse)
def get_session(session_id: str):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/close", response_model=SessionCloseResponse)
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
    return SessionCloseResponse(session_id=session_id, status="closed")


@app.post("/sessions/{session_id}/confirm-requirement", response_model=SessionResponse)
def confirm_requirement(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.confirm_requirement()
    _persist_session(session_id, convo)
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/reopen-requirement", response_model=SessionResponse)
def reopen_requirement(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.reopen_requirement()
    _persist_session(session_id, convo)
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/confirm-test", response_model=SessionResponse)
def confirm_test(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.confirm_test()
    _persist_session(session_id, convo)
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/reopen-test", response_model=SessionResponse)
def reopen_test(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.reopen_test()
    _persist_session(session_id, convo)
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/archive", response_model=SessionResponse)
def archive_session(session_id: str, req: EmptyActionRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    convo._coordinator.archive()
    _persist_session(session_id, convo)
    return SessionResponse(session_id=session_id, **_conversation_payload(convo))


@app.post("/sessions/{session_id}/suggest-final", response_model=SuggestFinalResponse)
def suggest_final(session_id: str, req: SuggestFinalRequest | None = None):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    payload = req or SuggestFinalRequest()
    try:
        result = engine.suggest_final(
            session=convo,
            scope=payload.scope,
            strictness=payload.strictness,
            include_test_cases=payload.include_test_cases,
            include_logic=payload.include_logic,
        )
        return SuggestFinalResponse(
            session_id=session_id,
            status=result.get("status", "suggested"),
            current_stage=result.get("current_stage", _conversation_payload(convo)["status"]),
            current_document=result.get("current_document"),
            suggested_document=result.get("suggested_document"),
            diff_summary=result.get("diff_summary", []),
            remaining_gaps=result.get("remaining_gaps", []),
            confidence=result.get("confidence"),
            notes=result.get("notes", []),
            needs_confirmation=result.get("needs_confirmation", True),
            suggestion_id=result.get("suggestion_id"),
            llm_raw_response=result.get("llm_raw_response"),
            llm_parse_error=result.get("llm_parse_error"),
        )
    except Exception as e:
        logger.error(f"API suggest-final error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/sessions/{session_id}/apply-suggestion", response_model=ApplySuggestionResponse)
def apply_suggestion(session_id: str, req: ApplySuggestionRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    if req.suggested_document is None and req.suggestion_id is None:
        raise HTTPException(status_code=400, detail="suggested_document or suggestion_id is required")

    try:
        result = engine.apply_suggestion(
            session=convo,
            suggested_document=req.suggested_document,
            suggestion_id=req.suggestion_id,
        )
        return ApplySuggestionResponse(
            session_id=session_id,
            status=result.get("status", "applied"),
            current_stage=result.get("current_stage", _conversation_payload(convo)["status"]),
            document=result.get("document"),
            diff_summary=result.get("diff_summary", []),
            pending_items=result.get("pending_items", []),
            notes=result.get("notes", []),
            llm_raw_response=result.get("llm_raw_response"),
            llm_parse_error=result.get("llm_parse_error"),
        )
    except Exception as e:
        logger.error(f"API apply-suggestion error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _persist_session(session_id: str, convo: StructuredConversation) -> None:
    payload = session_to_payload(session_id, convo)
    save_session_payload(session_data_dir / f"{session_id}.json", payload)


def _session_response(session_id: str, payload: dict, convo: StructuredConversation) -> SessionResponse:
    data = _conversation_payload(convo)
    data["status"] = payload.get("state").value if hasattr(payload.get("state"), "value") else str(payload.get("state"))
    data["message"] = payload.get("message")
    return SessionResponse(session_id=session_id, **data)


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
    }


def _structured_message(extraction: ExtractionResult | None) -> str | None:
    if extraction is None:
        return None
    if extraction.status.value == "invalid":
        parts = ["模型输出未能解析为有效 JSON，已保留原始响应供排查。"]
        if extraction.parse_error:
            parts.append(f"解析错误：{extraction.parse_error}")
        return "\n".join(parts)
    return None

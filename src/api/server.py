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
from loguru import logger
from pydantic import BaseModel, Field

from api.conversation_structured import StructuredConversation
from ingestion.indexer import create_client, get_collection
from retrieval import Retriever
from skills import SkillManager
from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.protocol import ExtractionResult, RequirementDocument


def load_config(path: str = "D:/Workplace/req-structuring-agent/configs/config.yaml") -> dict:
    load_dotenv()
    if not Path(path).exists():
        raise FileNotFoundError(f"Config not found: {path}")
    with open(path, encoding="utf-8") as f:
        text = f.read()

    def replace_env(match):
        return os.environ.get(match.group(1), "")

    text = re.sub(r"\$\{(\w+)\}", replace_env, text)
    return yaml.safe_load(text) or {}


config = load_config()

skill_manager = SkillManager()
vs_cfg = config.get("vector_store", {})
client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
retriever = Retriever(collection, config.get("retrieval", {}))
ai_client = LLMClient(config.get("ai", {}))
engine = StructuringEngine(skill_manager, retriever, ai_client, config.get("structuring", {}))

app = FastAPI(title="req-structuring-agent", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

session_store: dict[str, StructuredConversation] = {}


class AnalyzeRequest(BaseModel):
    text: str
    skill_name: str | None = None
    extracted_so_far: dict = Field(default_factory=dict)


class SessionCreateRequest(BaseModel):
    text: str
    skill_name: str | None = None


class SessionMessageRequest(BaseModel):
    text: str


class MissingFieldResponse(BaseModel):
    """缺失字段响应项。

    path: 缺失字段路径，统一使用结构化协议中的字段名。
    reason: 缺失原因或建议追问。
    priority: 缺失项优先级，取值 high / medium / low。
    """

    path: str
    reason: str
    priority: str = "medium"


class ErrorResponse(BaseModel):
    detail: str


class SuccessResponse(BaseModel):
    status: str
    message: str
    matched_skills: list[str]
    extracted_fields: dict
    missing_fields: list[MissingFieldResponse]
    similar_cases: list[dict]
    structured_card: dict | None = None


class StructuredAnalyzeResponse(BaseModel):
    status: str
    skill_name: str | None = None
    document: RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    message: str | None = None
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class SessionResponse(BaseModel):
    session_id: str
    status: str
    skill_name: str | None = None
    round: int = 0
    message: str | None = None
    document: RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    question_plan: dict | None = None
    history: list[dict] = Field(default_factory=list)
    similar_cases: list[dict] = Field(default_factory=list)
    llm_raw_response: str | None = None
    llm_parse_error: str | None = None


class SessionCloseResponse(BaseModel):
    session_id: str
    status: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "skills": skill_manager.list_skills(),
        "db_docs": collection.count(),
    }


@app.post("/analyze", response_model=SuccessResponse)
def analyze(req: AnalyzeRequest):
    try:
        if req.extracted_so_far and req.skill_name:
            result = engine.refine(req.text, req.skill_name, req.extracted_so_far)
        else:
            result = engine.process(req.text)

        if result["status"] == "no_skill_matched":
            return SuccessResponse(
                status="no_skill_matched",
                message=result.get("message", "未识别到活动类型，请描述更多细节"),
                matched_skills=[],
                extracted_fields={},
                missing_fields=[],
                similar_cases=[],
            )

        missing_list = [
            MissingFieldResponse(
                path=f["path"],
                reason=f["reason"],
                priority=str(f.get("priority", "medium")),
            )
            for f in result.get("missing_fields", [])
        ]

        return SuccessResponse(
            status=result["status"],
            message="已完成结构化" if result["status"] == "complete" else "请补充更多信息",
            matched_skills=result.get("matched_skills", []),
            extracted_fields=result.get("extracted_fields", {}),
            missing_fields=missing_list,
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
    convo = StructuredConversation(engine, config.get("structuring", {}).get("max_rounds", 5))
    session_store[session_id] = convo
    payload = convo.handle_input(req.text)
    return _session_response(session_id, payload, convo)


@app.post("/sessions/{session_id}/messages", response_model=SessionResponse)
def send_session_message(session_id: str, req: SessionMessageRequest):
    convo = session_store.get(session_id)
    if convo is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")
    payload = convo.handle_input(req.text)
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
    return SessionCloseResponse(session_id=session_id, status="closed")


def _session_response(session_id: str, payload: dict, convo: StructuredConversation) -> SessionResponse:
    data = _conversation_payload(convo)
    data["status"] = payload.get("state").value if hasattr(payload.get("state"), "value") else str(payload.get("state"))
    data["message"] = payload.get("message")
    return SessionResponse(session_id=session_id, **data)


def _conversation_payload(convo: StructuredConversation) -> dict:
    return {
        "status": convo.state.value,
        "skill_name": getattr(convo, "_skill_name", None),
        "round": convo.round,
        "message": None,
        "document": convo.document,
        "extraction": convo.extraction,
        "question_plan": convo.question_plan.model_dump() if convo.question_plan else None,
        "history": list(getattr(convo, "_history", [])),
        "similar_cases": list(getattr(convo, "_similar_cases", [])),
        "llm_raw_response": convo.llm_raw_response,
        "llm_parse_error": convo.llm_parse_error,
    }


def _structured_message(extraction: ExtractionResult | None) -> str | None:
    if extraction is None:
        return None
    if extraction.status.value == "invalid":
        parts = ["模型输出未解析成有效 JSON，已保留原始响应供排查。"]
        if extraction.parse_error:
            parts.append(f"解析错误：{extraction.parse_error}")
        return "\n".join(parts)
    return None

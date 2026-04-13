"""FastAPI server for requirement structuring."""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from pydantic import BaseModel, Field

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


class AnalyzeRequest(BaseModel):
    text: str
    skill_name: str | None = None
    extracted_so_far: dict = Field(default_factory=dict)


class FieldInfo(BaseModel):
    name: str
    type: str
    ask: str
    pitfall: str | None = None


class ErrorResponse(BaseModel):
    detail: str


class SuccessResponse(BaseModel):
    status: str
    message: str
    matched_skills: list[str]
    extracted_fields: dict
    missing_fields: list[FieldInfo]
    similar_cases: list[dict]
    structured_card: dict | None = None


class StructuredAnalyzeResponse(BaseModel):
    status: str
    skill_name: str | None = None
    document: RequirementDocument | None = None
    extraction: ExtractionResult | None = None
    message: str | None = None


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
            FieldInfo(
                name=f["name"],
                type=f.get("type", "string"),
                ask=f.get("ask", ""),
                pitfall=f.get("pitfall"),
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
            )

        document, skill_name, extraction = engine.process_structured(req.text)
        return StructuredAnalyzeResponse(
            status=extraction.status.value,
            skill_name=skill_name,
            document=document,
            extraction=extraction,
        )
    except ValueError as e:
        return StructuredAnalyzeResponse(status="no_skill_matched", message=str(e))
    except Exception as e:
        logger.error(f"API structured analyze error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

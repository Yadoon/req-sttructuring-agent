"""HTTP API — FastAPI 接口 (集成了完整的 StructuringEngine)"""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from loguru import logger
from pydantic import BaseModel

# ─── 初始化组件 ─────────────────────────────────────────────

def load_config(path: str = "D:/Workplace/req-structuring-agent/configs/config.yaml") -> dict:
    """加载配置"""
    load_dotenv()
    logger.debug(f"环境变量 QWEN_API_KEY: {os.environ.get('QWEN_API_KEY', '未设置')[:20]}...")

    if not Path(path).exists():
        raise FileNotFoundError(f"配置文件不存在: {path}")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    def replace_env(match):
        env_name = match.group(1)
        value = os.environ.get(env_name, "")
        logger.debug(f"替换环境变量: {env_name} = {'***' + value[-4:] if value else '(空)'}")
        return value

    text = re.sub(r"\$\{(\w+)\}", replace_env, text)
    config = yaml.safe_load(text)
    return config

config = load_config()

from skills import SkillManager
from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from ingestion.indexer import create_client, get_collection
from retrieval import Retriever

skill_manager = SkillManager()

vs_cfg = config.get("vector_store", {})
client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
retriever = Retriever(collection, config.get("retrieval", {}))

# ─── 详细记录 AI 配置 ──────────────────────────────────────
ai_config = config.get("ai", {})
logger.info("=" * 60)
logger.info("AI 配置详情:")
logger.info(f"  Provider: {ai_config.get('provider')}")
logger.info(f"  Providers 配置: {list(ai_config.get('providers', {}).keys())}")

qwen_cfg = ai_config.get("providers", {}).get("qwen", {})
logger.info(f"  Qwen 配置:")
logger.info(f"    Model: {qwen_cfg.get('model')}")
logger.info(f"    Base URL: {qwen_cfg.get('base_url')}")
logger.info(f"    API Key: {'***' + qwen_cfg.get('api_key', '')[-4:] if qwen_cfg.get('api_key') else '(空)'}")
logger.info("=" * 60)
ai_client = LLMClient(config.get("ai", {}))
engine = StructuringEngine(skill_manager, retriever, ai_client, config.get("structuring", {}))

app = FastAPI(title="策划需求结构化助手 (Integrated Engine)", version="0.2.0")


# ─── Request / Response Models ─────────────────────────────

class AnalyzeRequest(BaseModel):
    text: str
    skill_name: str | None = None  # 如果已知类型可跳过匹配
    extracted_so_far: dict = {}  # 用于多轮对话


class FieldInfo(BaseModel):
    name: str
    type: str
    ask: str
    pitfall: str | None = None


class ErrorResponse(BaseModel):
    detail: str


class SuccessResponse(BaseModel):
    status: str  # complete, need_more_info, no_skill_matched
    message: str
    matched_skills: list[str]
    extracted_fields: dict
    missing_fields: list[FieldInfo]
    similar_cases: list[dict]


# ─── Endpoints ─────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status": "ok",
        "skills": skill_manager.list_skills(),
        "db_docs": collection.count()
    }


@app.post("/analyze", response_model=SuccessResponse)
def analyze(req: AnalyzeRequest):
    """
    完整分析接口:
    1. 提取字段 (含 LLM 意图识别 fallback)
    2. 检查缺失
    3. 返回反问列表
    """
    try:
        if req.extracted_so_far and req.skill_name:
            # 多轮补充模式
            logger.info(f"Refine 模式: {req.skill_name}")
            result = engine.refine(req.text, req.skill_name, req.extracted_so_far)
        else:
            # 首轮分析模式
            logger.info(f"Process 模式: {req.text}")
            result = engine.process(req.text)

        # 格式转换
        if result["status"] == "no_skill_matched":
            return SuccessResponse(
                status="no_skill_matched",
                message=result.get("message", "未识别到活动类型"),
                matched_skills=[],
                extracted_fields={},
                missing_fields=[],
                similar_cases=[],
            )

        # 构造 missing_fields
        missing_list = []
        for f in result.get("missing_fields", []):
            missing_list.append(FieldInfo(
                name=f["name"],
                type=f.get("type", "string"),
                ask=f.get("ask", ""),
                pitfall=f.get("pitfall"),
            ))

        return SuccessResponse(
            status=result["status"],
            message="提取成功" if result["status"] == "complete" else "请补充缺失字段",
            matched_skills=result.get("matched_skills", []),
            extracted_fields=result.get("extracted_fields", {}),
            missing_fields=missing_list,
            similar_cases=result.get("similar_cases", []),
        )

    except Exception as e:
        logger.error(f"API 处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

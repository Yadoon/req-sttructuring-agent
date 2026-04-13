"""服务入口 — CLI / API"""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from loguru import logger


def load_config(path: str = "D:/Workplace/req-structuring-agent/configs/config.yaml") -> dict:
    """加载 YAML 配置，支持 ${ENV_VAR} 环境变量替换"""
    load_dotenv()
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(
        r"\$\{(\w+)\}",
        lambda m: os.environ.get(m.group(1), ""),
        text,
    )
    return yaml.safe_load(text)


def main():
    """CLI 入口 — 初始化所有组件并启动交互"""
    config = load_config()
    logger.info("req-structuring-agent 启动")

    # 1. 初始化 SkillManager
    from skills import SkillManager
    skill_manager = SkillManager()
    logger.info(f"已加载 {len(skill_manager.list_skills())} 个 Skill")

    # 2. 初始化 ChromaDB + Retriever
    from ingestion.indexer import create_client, get_collection
    from retrieval import Retriever

    vs_cfg = config.get("vector_store", {})
    client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
    collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
    retriever = Retriever(collection, config.get("retrieval", {}))
    logger.info(f"向量库: {collection.count()} 个文档")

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

    # 3. 初始化 LLM 客户端
    from structuring.llm_client import LLMClient
    ai_client = LLMClient(config.get("ai", {}))

    # 4. 初始化 StructuringEngine
    from structuring import StructuringEngine
    engine = StructuringEngine(
        skill_manager, retriever, ai_client,
        config.get("structuring", {}),
    )

    # 5. 启动 CLI 交互
    from api.conversation import Conversation
    from api.cli import run_cli

    conversation = Conversation(engine, config.get("structuring", {}).get("max_rounds", 5))
    run_cli(conversation)


if __name__ == "__main__":
    main()

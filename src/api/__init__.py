"""Service entrypoint for CLI and API bootstrap."""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from loguru import logger


def load_config(path: str | None = None) -> dict:
    """Load YAML config and support ${ENV_VAR} substitution."""
    load_dotenv()
    config_path = Path(path) if path is not None else Path(__file__).resolve().parents[2] / "configs" / "config.yaml"
    with open(config_path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(
        r"\$\{(\w+)\}",
        lambda m: os.environ.get(m.group(1), ""),
        text,
    )
    return yaml.safe_load(text) or {}


def main():
    """CLI entry point that initializes all components and starts the interactive loop."""
    config = load_config()
    logger.info("req-structuring-agent started")

    from skills import SkillManager

    skill_manager = SkillManager()
    logger.info(f"Loaded {len(skill_manager.list_skills())} skills")

    from ingestion.indexer import create_client, get_collection
    from retrieval import Retriever

    vs_cfg = config.get("vector_store", {})
    client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
    collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
    retriever = Retriever(collection, config.get("retrieval", {}))
    logger.info(f"Vector store documents: {collection.count()}")

    ai_config = config.get("ai", {})
    logger.info("=" * 60)
    logger.info("AI configuration details:")
    logger.info(f"  Provider: {ai_config.get('provider')}")
    logger.info(f"  Providers: {list(ai_config.get('providers', {}).keys())}")

    qwen_cfg = ai_config.get("providers", {}).get("qwen", {})
    logger.info("  Qwen configuration:")
    logger.info(f"    Model: {qwen_cfg.get('model')}")
    logger.info(f"    Base URL: {qwen_cfg.get('base_url')}")
    logger.info(f"    API Key: {'***' + qwen_cfg.get('api_key', '')[-4:] if qwen_cfg.get('api_key') else '(empty)'}")
    logger.info("=" * 60)

    from structuring.llm_client import LLMClient

    ai_client = LLMClient(config.get("ai", {}))

    from structuring import StructuringEngine

    engine = StructuringEngine(
        skill_manager,
        retriever,
        ai_client,
        config.get("structuring", {}),
    )

    from api.conversation import Conversation
    from api.cli import run_cli

    conversation = Conversation(engine, config.get("structuring", {}).get("max_rounds", 100))
    run_cli(conversation)


if __name__ == "__main__":
    main()

"""Benchmark the end-to-end suggest-final request latency."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from api import load_config
from ingestion.indexer import create_client, get_collection
from retrieval import Retriever
from skills import SkillManager
from structuring import StructuringEngine
from structuring.schema import RequirementDraft
from structuring.llm_client import LLMClient


def build_engine() -> StructuringEngine:
    config = load_config()
    skill_manager = SkillManager()

    vs_cfg = config.get("vector_store", {})
    client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
    collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
    retriever = Retriever(collection, config.get("retrieval", {}))
    ai_client = LLMClient(config.get("ai", {}))
    return StructuringEngine(skill_manager, retriever, ai_client, config.get("structuring", {}))


def build_session() -> SimpleNamespace:
    draft = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "monthly gift pack"},
            "source_facts": [{"text": "monthly gift pack"}],
        }
    )
    context = SimpleNamespace(
        session_id="bench_suggest_final",
        stage="draft_requirement",
        skill_name="gift_pack",
        document=draft,
        suggestion_cache={},
    )
    return SimpleNamespace(document=draft, _coordinator=SimpleNamespace(context=context))


def main() -> None:
    engine = build_engine()
    for run_idx in (1, 2):
        session = build_session()
        start = time.perf_counter()
        result = engine.suggest_final(session=session)
        elapsed = time.perf_counter() - start

        suggested = result["suggested_document"] or {}
        print(f"run={run_idx}")
        print(f"elapsed_seconds={elapsed:.3f}")
        print(f"status={result['status']}")
        print(f"suggestion_id={result['suggestion_id']}")
        print(f"current_stage={result['current_stage']}")
        print(f"activity_name={suggested.get('activity', {}).get('name')}")
        print(f"metadata_project_id={suggested.get('metadata', {}).get('project_id')}")
        print(f"tool_sections={len(suggested.keys())}")
        print("---")


if __name__ == "__main__":
    main()

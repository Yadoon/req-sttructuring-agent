"""检索层测试 — 验证 Retriever 语义检索 + metadata 过滤"""

import pytest
from pathlib import Path

from ingestion.seed_loader import load_seed_files
from ingestion.indexer import create_client, get_collection, upsert_chunks
from retrieval import Retriever


@pytest.fixture(scope="module")
def collection():
    """创建临时 ChromaDB collection 并入库种子数据"""
    import chromadb

    client = chromadb.EphemeralClient()
    coll = client.get_or_create_collection("test_planning_docs")

    seed_dir = Path(__file__).parent.parent / "data" / "seed"
    chunks = load_seed_files(seed_dir)
    assert len(chunks) > 0, "种子数据为空"
    upsert_chunks(coll, chunks)
    return coll


@pytest.fixture
def retriever(collection):
    return Retriever(collection, config={"top_k": 3, "min_similarity": 0.6})


class TestRetriever:
    def test_search_returns_results(self, retriever):
        """基本检索: 应返回非空结果"""
        results = retriever.search("限时礼包")
        assert len(results) > 0

    def test_search_result_structure(self, retriever):
        """检索结果结构: 包含 text, metadata, distance, id"""
        results = retriever.search("礼包")
        r = results[0]
        assert "text" in r
        assert "metadata" in r
        assert "distance" in r
        assert "id" in r

    def test_search_gift_pack_query(self, retriever):
        """查询'限时礼包'应返回礼包类型的案例"""
        results = retriever.search("限时礼包")
        types = [r["metadata"].get("type", "") for r in results]
        assert "礼包" in types, f"期望返回礼包类型, 实际: {types}"

    def test_search_with_type_filter(self, retriever):
        """metadata 过滤: 指定 activity_type='礼包' 只返回礼包"""
        results = retriever.search("活动", activity_type="礼包")
        for r in results:
            assert r["metadata"].get("type") == "礼包", f"过滤失效: {r['metadata']}"

    def test_search_recharge_with_filter(self, retriever):
        """metadata 过滤: 指定 activity_type='充值活动' 返回充值类型"""
        results = retriever.search("充值返利", activity_type="充值活动")
        assert len(results) > 0
        for r in results:
            assert r["metadata"].get("type") == "充值活动"

    def test_search_checkin_query(self, retriever):
        """查询'签到'应返回签到类型"""
        results = retriever.search("每日签到奖励")
        types = [r["metadata"].get("type", "") for r in results]
        assert "签到" in types, f"期望返回签到类型, 实际: {types}"

    def test_search_top_k(self, retriever):
        """top_k 限制结果数"""
        results = retriever.search("礼包", top_k=1)
        assert len(results) == 1

    def test_search_distance_order(self, retriever):
        """结果按距离排序（距离越小越相似）"""
        results = retriever.search("限时礼包", top_k=3)
        if len(results) >= 2:
            distances = [r["distance"] for r in results if r["distance"] is not None]
            assert distances == sorted(distances), f"距离未排序: {distances}"

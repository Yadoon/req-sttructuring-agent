"""Retrieval layer tests using inline samples instead of /data/seed."""

import pytest

from retrieval import Retriever


@pytest.fixture(scope="module")
def collection():
    import chromadb

    client = chromadb.EphemeralClient()
    coll = client.get_or_create_collection("test_planning_docs")
    coll.upsert(
        ids=["gift_pack_demo", "recharge_demo", "checkin_demo"],
        documents=[
            "周年庆限时礼包，5月1日开始，5月5日结束，限购1次，售价18钻石，包含金币x1000和皮肤券x1。",
            "新春充值返利活动，充值满100送限定皮肤，充值满300再送头像框。",
            "三月签到活动，每日签到可获得体力和金币奖励，连续签到7天解锁额外奖励。",
        ],
        metadatas=[
            {"type": "礼包", "name": "周年庆礼包"},
            {"type": "充值活动", "name": "新春充值返利"},
            {"type": "签到", "name": "三月签到活动"},
        ],
    )
    return coll


@pytest.fixture
def retriever(collection):
    return Retriever(collection, config={"top_k": 3, "min_similarity": 0.6})


class TestRetriever:
    def test_search_returns_results(self, retriever):
        results = retriever.search("限时礼包")
        assert len(results) > 0

    def test_search_result_structure(self, retriever):
        results = retriever.search("礼包")
        r = results[0]
        assert "text" in r
        assert "metadata" in r
        assert "distance" in r
        assert "id" in r

    def test_search_gift_pack_query(self, retriever):
        results = retriever.search("限时礼包")
        types = [r["metadata"].get("type", "") for r in results]
        assert "礼包" in types

    def test_search_with_type_filter(self, retriever):
        results = retriever.search("活动", activity_type="礼包")
        for r in results:
            assert r["metadata"].get("type") == "礼包"

    def test_search_recharge_with_filter(self, retriever):
        results = retriever.search("充值活动", activity_type="充值活动")
        assert len(results) > 0
        for r in results:
            assert r["metadata"].get("type") == "充值活动"

    def test_search_checkin_query(self, retriever):
        results = retriever.search("每日签到奖励")
        types = [r["metadata"].get("type", "") for r in results]
        assert "签到" in types

    def test_search_top_k(self, retriever):
        results = retriever.search("礼包", top_k=1)
        assert len(results) == 1

    def test_search_distance_order(self, retriever):
        results = retriever.search("限时礼包", top_k=3)
        if len(results) >= 2:
            distances = [r["distance"] for r in results if r["distance"] is not None]
            assert distances == sorted(distances)

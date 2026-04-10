"""结构化引擎测试 — mock LLM，验证 process/refine 流程"""

import pytest

from skills import SkillManager
from retrieval import Retriever
from structuring import StructuringEngine


class MockAIClient:
    """Mock AI 客户端 — 返回预设的提取结果"""

    def __init__(self, response: dict | None = None):
        self._response = response or {}
        self.call_count = 0
        self.last_messages = None

    def set_response(self, response: dict):
        self._response = response

    def chat(self, messages, temperature=0.3):
        self.call_count += 1
        self.last_messages = messages
        import json
        return json.dumps(self._response, ensure_ascii=False)

    def extract_json(self, messages, temperature=0.1):
        self.call_count += 1
        self.last_messages = messages
        return self._response


class MockRetriever:
    """Mock 检索器"""

    def __init__(self, results: list[dict] | None = None):
        self._results = results or []

    def search(self, query, activity_type=None, top_k=None):
        return self._results


@pytest.fixture
def skill_manager():
    return SkillManager()


@pytest.fixture
def mock_ai():
    return MockAIClient()


@pytest.fixture
def mock_retriever():
    return MockRetriever([
        {
            "text": "情人节限定礼包，售价18钻石...",
            "metadata": {"type": "礼包"},
            "distance": 0.3,
            "id": "情人节限定礼包",
        }
    ])


@pytest.fixture
def engine(skill_manager, mock_retriever, mock_ai):
    return StructuringEngine(skill_manager, mock_retriever, mock_ai)


class TestStructuringEngine:
    def test_process_no_skill_match(self, engine):
        """无法匹配 skill 时返回 no_skill_matched"""
        result = engine.process("今天天气不错")
        assert result["status"] == "no_skill_matched"
        assert result["matched_skills"] == []

    def test_process_matches_skill(self, engine, mock_ai):
        """匹配到礼包 skill"""
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
        })
        result = engine.process("五一限时礼包，5月1日开售")
        assert "礼包" in result["matched_skills"]

    def test_process_returns_extracted_fields(self, engine, mock_ai):
        """process() 返回 AI 提取的字段"""
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
        })
        result = engine.process("五一限时礼包，5月1日到3日")
        assert result["extracted_fields"]["activity.name"] == "五一礼包"
        assert "time.start" in result["extracted_fields"]

    def test_process_detects_missing_fields(self, engine, mock_ai):
        """提取不完整时 status=need_more_info，missing_fields 非空"""
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            # 缺少 time.end, purchase.limit_per_user, purchase.price, content.items
        })
        result = engine.process("五一限时礼包")
        assert result["status"] == "need_more_info"
        assert len(result["missing_fields"]) > 0
        missing_names = [f["name"] for f in result["missing_fields"]]
        assert "time.end" in missing_names
        assert "purchase.limit_per_user" in missing_names

    def test_process_complete_when_all_fields(self, engine, mock_ai):
        """所有必填字段都提取到时 status=complete"""
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
            "purchase.price": "18钻石",
            "content.items": [{"name": "金币", "count": 1000}],
        })
        result = engine.process("五一限时礼包")
        assert result["status"] == "complete"
        assert result["missing_fields"] == []
        assert result["structured_card"] is not None

    def test_process_includes_similar_cases(self, engine, mock_ai):
        """返回结果包含相似案例"""
        mock_ai.set_response({"activity.name": "五一礼包"})
        result = engine.process("五一限时礼包")
        assert "similar_cases" in result
        assert len(result["similar_cases"]) > 0

    def test_process_calls_ai(self, engine, mock_ai):
        """process() 调用了 AI 客户端"""
        mock_ai.set_response({"activity.name": "五一礼包"})
        engine.process("五一限时礼包")
        assert mock_ai.call_count == 1

    def test_refine_merges_fields(self, engine, mock_ai):
        """refine() 合并已有字段和新提取字段"""
        existing = {
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
        }
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
        })
        result = engine.refine("结束时间5月3日，限购1次", "礼包", existing)
        assert result["extracted_fields"]["time.end"] == "2026-05-03T23:59:59"
        assert result["extracted_fields"]["activity.name"] == "五一礼包"  # 旧字段保留
        assert result["extracted_fields"]["purchase.limit_per_user"] == 1

    def test_refine_reduces_missing(self, engine, mock_ai):
        """refine() 后缺失字段减少"""
        existing = {"activity.name": "五一礼包"}
        mock_ai.set_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
            "purchase.price": "18钻石",
            "content.items": [{"name": "金币", "count": 1000}],
        })
        result = engine.refine("补充完整信息", "礼包", existing)
        assert result["status"] == "complete"
        assert result["missing_fields"] == []

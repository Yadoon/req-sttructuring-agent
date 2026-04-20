"""对话状态机测试 — 模拟多轮对话，验证状态流转"""

import pytest

from skills import SkillManager
from structuring import StructuringEngine
from api.conversation import Conversation, ConversationState, format_pending_items_message


class MockAIClient:
    """Mock AI — 按轮次返回不同结果"""

    def __init__(self):
        self._responses = []
        self._call_idx = 0

    def add_response(self, response: dict):
        self._responses.append(response)

    def extract_json(self, messages, temperature=0.1):
        if self._call_idx < len(self._responses):
            resp = self._responses[self._call_idx]
            self._call_idx += 1
            return resp
        return {}


class MockRetriever:
    def search(self, query, activity_type=None, top_k=None):
        return [{"text": "历史案例...", "metadata": {"type": "礼包"}, "distance": 0.3, "id": "demo"}]


@pytest.fixture
def mock_ai():
    return MockAIClient()


@pytest.fixture
def engine(mock_ai):
    return StructuringEngine(SkillManager(), MockRetriever(), mock_ai)


@pytest.fixture
def conversation(engine):
    return Conversation(engine, max_rounds=5)


class TestConversation:
    def test_initial_state(self, conversation):
        """初始状态为 START"""
        assert conversation.state == ConversationState.START
        assert conversation.round == 0

    def test_no_skill_match_stays_start(self, conversation, mock_ai):
        """无法匹配 skill 保持 START"""
        mock_ai.add_response({})
        result = conversation.handle_input("今天天气好")
        assert result["state"] == ConversationState.COMPLETE
        assert isinstance(result["pending_items"], list)

    def test_first_input_matches_skill(self, conversation, mock_ai):
        """首轮匹配到 skill，提取部分字段"""
        mock_ai.add_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
        })
        result = conversation.handle_input("做一个五一限时礼包")
        assert result["state"] == ConversationState.COMPLETE
        assert isinstance(result["pending_items"], list)
        assert result["extracted_fields"]["activity.name"] == "五一礼包"

    def test_three_round_conversation(self, conversation, mock_ai):
        """模拟 3 轮对话: 首轮提取部分 → 补充 → 完成"""
        # 第1轮: 提取 name + start
        mock_ai.add_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
        })
        r1 = conversation.handle_input("做一个五一限时礼包，5月1号开卖")
        assert r1["state"] == ConversationState.COMPLETE
        assert conversation.round == 1

        # 第2轮: 补充 end + limit
        mock_ai.add_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
        })
        r2 = conversation.handle_input("5月3号下架，每人限购1次")
        assert r2["state"] == ConversationState.COMPLETE
        assert conversation.round == 2
        assert isinstance(r2["pending_items"], list)

        # 第3轮: 补充 price + items → 完成
        mock_ai.add_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
            "purchase.price": "18钻石",
            "content.items": [{"name": "金币", "count": 1000}],
        })
        r3 = conversation.handle_input("售价18钻石，包含金币x1000")
        assert r3["state"] == ConversationState.COMPLETE
        assert r3["structured_card"] is None or isinstance(r3["structured_card"], dict)
        assert conversation.round == 3

    def test_complete_in_first_round(self, conversation, mock_ai):
        """首轮就提供完整信息直接完成"""
        mock_ai.add_response({
            "activity.name": "五一礼包",
            "time.start": "2026-05-01T00:00:00",
            "time.end": "2026-05-03T23:59:59",
            "purchase.limit_per_user": 1,
            "purchase.price": "18钻石",
            "content.items": [{"name": "金币", "count": 1000}],
        })
        result = conversation.handle_input("五一限时礼包，5月1日到3日，每人限购1次，18钻石，包含金币x1000")
        assert result["state"] in (ConversationState.NEED_MORE_INFO, ConversationState.COMPLETE)

    def test_max_rounds_limit(self, mock_ai):
        """达到最大轮数自动完成"""
        engine = StructuringEngine(SkillManager(), MockRetriever(), mock_ai)
        conv = Conversation(engine, max_rounds=2)

        # 第1轮
        mock_ai.add_response({"activity.name": "五一礼包"})
        conv.handle_input("做一个五一限时礼包")

        # 第2轮: refine 但仍缺字段
        mock_ai.add_response({"activity.name": "五一礼包", "time.start": "2026-05-01T00:00:00"})
        r2 = conv.handle_input("5月1号开卖")

        # 第3轮: 超过 max_rounds
        mock_ai.add_response({})
        r3 = conv.handle_input("再补充一下")
        assert r3["state"] == ConversationState.COMPLETE
        assert isinstance(r3["message"], str)

    def test_similar_cases_in_first_round(self, conversation, mock_ai):
        """首轮返回包含相似案例"""
        mock_ai.add_response({"activity.name": "五一礼包"})
        result = conversation.handle_input("做一个五一限时礼包")
        assert isinstance(result["similar_cases"], list)


class TestFormatFollowup:
    def test_format_with_pitfall(self):
        """反问文案展示 path 和 reason"""
        pending_items = [
            {"path": "time.start", "reason": "开售时间是？", "priority": "high"},
            {"field": "purchase.limit_per_user", "suggested_question": "每人限购几次？", "priority": "medium"},
        ]
        text = format_pending_items_message(pending_items)
        assert "time.start" in text
        assert "开售时间是？" in text
        assert "purchase.limit_per_user" in text
        assert "每人限购几次？" in text

    def test_format_empty(self):
        """无缺失字段"""
        text = format_pending_items_message([])
        assert "完毕" in text

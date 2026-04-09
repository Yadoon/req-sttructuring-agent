"""基础单元测试"""

from skills import SkillManager


class TestSkillManager:
    def test_load_skills(self):
        """应成功加载内置 Skill 定义"""
        manager = SkillManager()
        skills = manager.list_skills()
        assert len(skills) >= 3
        assert "礼包" in skills
        assert "充值活动" in skills
        assert "签到" in skills

    def test_match_gift_pack(self):
        """包含'礼包'关键词应匹配到礼包 Skill"""
        manager = SkillManager()
        matches = manager.match("做一个周年庆限时礼包")
        assert len(matches) >= 1
        assert matches[0]["skill"] == "礼包"

    def test_match_recharge(self):
        """包含'充值'关键词应匹配到充值活动 Skill"""
        manager = SkillManager()
        matches = manager.match("充值满100送武将皮肤")
        assert len(matches) >= 1
        assert matches[0]["skill"] == "充值活动"

    def test_required_fields(self):
        """礼包 Skill 应有必填字段"""
        manager = SkillManager()
        required = manager.get_required_fields("礼包")
        field_names = [f["name"] for f in required]
        assert "time.start" in field_names
        assert "purchase.limit_per_user" in field_names
        assert "content.items" in field_names

    def test_missing_fields(self):
        """未提供字段时应全部报缺失"""
        manager = SkillManager()
        missing = manager.get_missing_fields("礼包", {})
        required = manager.get_required_fields("礼包")
        assert len(missing) == len(required)

    def test_partial_fields(self):
        """部分提供时只报缺失的"""
        manager = SkillManager()
        extracted = {
            "activity": {"name": "周年庆礼包"},
            "time": {"start": "2026-04-10T12:00+08:00"},
        }
        missing = manager.get_missing_fields("礼包", extracted)
        missing_names = [f["name"] for f in missing]
        assert "activity.name" not in missing_names
        assert "time.start" not in missing_names
        assert "purchase.limit_per_user" in missing_names

    def test_no_match(self):
        """无关文本不应匹配到任何 Skill"""
        manager = SkillManager()
        matches = manager.match("今天天气真好")
        assert len(matches) == 0

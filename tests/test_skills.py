"""Skill manager tests."""

from skills import SkillManager


class TestSkillManager:
    def test_load_skills(self):
        manager = SkillManager()
        skills = manager.list_skills()
        assert len(skills) >= 3
        assert "活动" in skills
        assert "签到" in skills
        assert "礼包" in skills

    def test_match_checkin_more_specific_than_gift_pack(self):
        manager = SkillManager()
        matches = manager.match("我想设计签到活动，每月签到礼包也要支持")
        assert len(matches) >= 1
        assert matches[0]["skill"] == "签到"

    def test_suggest_skill_is_separate_from_match(self):
        manager = SkillManager()
        suggestion = manager.suggest_skill("我想设计签到活动，每月签到礼包也要支持")
        assert suggestion is not None
        assert suggestion["skill"] == "签到"
        assert suggestion["score"] >= 12
        assert "签到" in suggestion["matched_aliases"]
        matches = manager.match("我想设计签到活动，每月签到礼包也要支持")
        assert matches[0]["skill"] == "签到"

    def test_match_gift_pack(self):
        manager = SkillManager()
        matches = manager.match("我想做一个限时礼包活动")
        assert len(matches) >= 1
        assert matches[0]["skill"] == "礼包"

    def test_match_recharge(self):
        manager = SkillManager()
        matches = manager.match("我要做一个充值100的活动")
        assert len(matches) >= 1
        assert matches[0]["skill"] == "充值活动"

    def test_required_fields(self):
        manager = SkillManager()
        required = manager.get_required_fields("礼包")
        field_names = [f["name"] for f in required]
        assert "time.start" in field_names
        assert "purchase.limit_per_user" in field_names
        assert "content.items" in field_names

    def test_pending_items(self):
        manager = SkillManager()
        pending_items = manager.get_pending_items("礼包", {})
        required = manager.get_required_fields("礼包")
        assert len(pending_items) == len(required)
        assert "name" not in pending_items[0]
        assert "type" not in pending_items[0]
        assert "ask" not in pending_items[0]

    def test_optional_fields(self):
        manager = SkillManager()
        extracted = {
            "activity": {"name": "每月签到礼包"},
            "time": {"start": "2026-04-10T12:00+08:00"},
        }
        pending_items = manager.get_pending_items("礼包", extracted)
        pending_names = [f["path"] for f in pending_items]
        assert "activity.name" not in pending_names
        assert "time.start" not in pending_names
        assert "purchase.limit_per_user" in pending_names

    def test_no_match(self):
        manager = SkillManager()
        matches = manager.match("杩欐槸涓€涓畬鍏ㄦ棤鍏崇殑璇濋")
        assert len(matches) == 0

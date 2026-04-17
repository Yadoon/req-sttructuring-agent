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

    def test_missing_fields(self):
        manager = SkillManager()
        missing = manager.get_missing_fields("礼包", {})
        required = manager.get_required_fields("礼包")
        assert len(missing) == len(required)

    def test_partial_fields(self):
        manager = SkillManager()
        extracted = {
            "activity": {"name": "每月签到礼包"},
            "time": {"start": "2026-04-10T12:00+08:00"},
        }
        missing = manager.get_missing_fields("礼包", extracted)
        missing_names = [f["name"] for f in missing]
        assert "activity.name" not in missing_names
        assert "time.start" not in missing_names
        assert "purchase.limit_per_user" in missing_names

    def test_no_match(self):
        manager = SkillManager()
        matches = manager.match("这是一个完全无关的话题")
        assert len(matches) == 0

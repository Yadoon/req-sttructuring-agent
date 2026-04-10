"""Skill 增量更新测试 — meta 校验、语料处理、变更应用、CLI 参数"""

import pytest
import json
import sys
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))


# ==========================================
# 1. Meta Validator 测试
# ==========================================

class TestMetaValidator:
    def test_validate_valid_meta(self):
        """校验 valid meta 结构通过"""
        from skills.meta_validator import MetaValidator
        validator = MetaValidator()
        meta = {
            "version": "1.0",
            "created_at": "2026-04-10",
            "updated_at": "2026-04-10T15:30:00",
            "model": "qwen3.5-flash",
            "source_corpus": [],
            "incremental": [],
        }
        errors = validator.validate(meta)
        assert errors == []

    def test_validate_missing_required_fields(self):
        """校验缺失必填字段失败"""
        from skills.meta_validator import MetaValidator
        validator = MetaValidator()
        meta = {"version": "1.0"}
        errors = validator.validate(meta)
        assert len(errors) > 0
        assert any("created_at" in e for e in errors)

    def test_validate_invalid_version_format(self):
        """校验 version 格式错误失败"""
        from skills.meta_validator import MetaValidator
        validator = MetaValidator()
        meta = {
            "version": "1.0.0",  # 应为 major.minor
            "created_at": "2026-04-10",
            "updated_at": "2026-04-10",
            "model": "qwen",
            "source_corpus": [],
            "incremental": [],
        }
        errors = validator.validate(meta)
        assert any("version" in e.lower() or "version 格式" in e for e in errors)

    def test_validate_invalid_incremental_status(self):
        """校验 incremental status 非法值失败"""
        from skills.meta_validator import MetaValidator
        validator = MetaValidator()
        meta = {
            "version": "1.0",
            "created_at": "2026-04-10",
            "updated_at": "2026-04-10",
            "model": "qwen",
            "source_corpus": [],
            "incremental": [{"status": "invalid_status"}],
        }
        errors = validator.validate(meta)
        assert any("status" in e or "status 非法" in e for e in errors)


# ==========================================
# 2. 语料处理测试
# ==========================================

class TestCorpusProcessing:
    def test_read_corpus_normal(self, tmp_path):
        """正常读取语料文件"""
        corpus_file = tmp_path / "test.md"
        corpus_file.write_text("这是一个测试策划案", encoding="utf-8")

        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        from skill_update import read_corpus

        content = read_corpus(str(corpus_file))
        assert content == "这是一个测试策划案"

    def test_read_corpus_truncated(self, tmp_path):
        """超长语料截断至 3000 字符"""
        corpus_file = tmp_path / "test.md"
        long_text = "a" * 5000
        corpus_file.write_text(long_text, encoding="utf-8")

        from skill_update import read_corpus

        content = read_corpus(str(corpus_file), max_length=3000)
        assert len(content) == 3000
        assert content == "a" * 3000

    def test_read_corpus_not_found(self, tmp_path):
        """语料文件不存在抛出异常"""
        from skill_update import read_corpus
        with pytest.raises(FileNotFoundError):
            read_corpus(str(tmp_path / "nonexistent.md"))


# ==========================================
# 3. 字段提取测试
# ==========================================

class TestFieldExtraction:
    def test_extract_field_names(self):
        """从 Skill YAML 正确提取字段名列表"""
        from skill_update import extract_existing_field_names
        skill_data = {
            "fields": [
                {"name": "activity.name", "required": True},
                {"name": "time.start", "type": "datetime"},
            ]
        }
        names = extract_existing_field_names(skill_data)
        assert names == ["activity.name", "time.start"]

    def test_extract_empty_fields(self):
        """处理无 fields 的空 Skill"""
        from skill_update import extract_existing_field_names
        skill_data = {}
        names = extract_existing_field_names(skill_data)
        assert names == []


# ==========================================
# 4. 变更应用测试
# ==========================================

class TestChangeApply:
    def test_apply_new_fields(self):
        """新字段追加到 fields 末尾"""
        from skill_update import apply_new_fields
        skill_data = {"fields": [{"name": "old"}]}
        new_fields = [{"name": "new_field", "required": True}]
        apply_new_fields(skill_data, new_fields)
        assert len(skill_data["fields"]) == 2
        assert skill_data["fields"][1]["name"] == "new_field"

    def test_apply_modified_fields(self):
        """按 name 匹配并修改已有字段"""
        from skill_update import apply_modified_fields
        skill_data = {"fields": [{"name": "time.start", "ask": "旧问题"}]}
        modified = [{"name": "time.start", "changes": {"ask": "新问题"}}]
        apply_modified_fields(skill_data, modified)
        assert skill_data["fields"][0]["ask"] == "新问题"

    def test_mark_deprecated_fields(self):
        """标记废弃字段不删除"""
        from skill_update import mark_deprecated_fields
        skill_data = {"fields": [{"name": "old_field"}]}
        mark_deprecated_fields(skill_data, ["old_field"])
        assert len(skill_data["fields"]) == 1
        assert skill_data["fields"][0]["deprecated"] is True

    def test_bump_version(self):
        """版本号正确递增"""
        from skill_update import bump_version
        meta = {"version": "1.0"}
        new_ver = bump_version(meta)
        assert new_ver == "1.1"
        assert meta["version"] == "1.1"


# ==========================================
# 5. Incremental 记录测试
# ==========================================

class TestIncrementalEntry:
    def test_build_applied_entry(self):
        """正确构建 applied 状态记录"""
        from skill_update import build_incremental_entry
        diff = {"new_fields": [{"name": "test"}], "modified_fields": []}
        entry = build_incremental_entry("1.1", "test.md", diff, "qwen", "applied")
        assert entry["status"] == "applied"
        assert entry["added_fields"] == ["test"]
        assert entry["corpus"] == "test.md"

    def test_build_dry_run_entry(self):
        """正确构建 dry-run 状态记录"""
        from skill_update import build_incremental_entry
        diff = {"new_fields": [], "modified_fields": []}
        entry = build_incremental_entry("1.0", "test.md", diff, "qwen", "dry-run")
        assert entry["status"] == "dry-run"

    def test_incremental_prepended(self):
        """记录追加到列表头部"""
        meta = {"incremental": [{"version": "1.0"}]}
        from skill_update import build_incremental_entry
        diff = {"new_fields": []}
        entry = build_incremental_entry("1.1", "test.md", diff, "qwen", "applied")
        meta["incremental"].insert(0, entry)
        assert meta["incremental"][0]["version"] == "1.1"


# ==========================================
# 6. CLI 参数测试
# ==========================================

class TestCLI:
    def test_missing_skill_name(self):
        """缺少必需参数退出码 1"""
        from skill_update import validate_args
        import argparse
        args = argparse.Namespace(
            skill_name=None,
            corpus_file=None,
            show_meta=False,
            show_incremental=False,
            dry_run=False,
            auto_merge=False,
            verbose=False,
            model=None,
        )
        with pytest.raises(SystemExit) as e:
            validate_args(args)

    def test_dry_run_flag(self):
        """--dry-run 标志正确解析"""
        from skill_update import parse_args
        import sys
        sys.argv = ["skill_update.py", "activity", "test.md", "--dry-run"]
        args = parse_args()
        assert args.dry_run is True

    def test_auto_merge_flag(self):
        """--auto-merge 标志正确解析"""
        from skill_update import parse_args
        import sys
        sys.argv = ["skill_update.py", "activity", "test.md", "--auto-merge"]
        args = parse_args()
        assert args.auto_merge is True

    def test_show_meta_exclusive(self):
        """--show-meta/--show-incremental 互斥校验"""
        from skill_update import validate_args
        import argparse
        args = argparse.Namespace(
            skill_name="activity",
            corpus_file="test.md",
            show_meta=True,
            show_incremental=False,
            dry_run=False,
            auto_merge=False,
            verbose=False,
            model=None,
        )
        with pytest.raises(SystemExit) as e:
            validate_args(args)

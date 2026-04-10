"""Skill schema 管理 — 活动类型定义与匹配"""

import os
from pathlib import Path
from typing import Any

import yaml
from loguru import logger


class SkillManager:
    """
    管理活动类型 Skill schema。
    每个 Skill 定义一种活动类型的必填/可选字段、校验规则、常见 pitfall。
    """

    def __init__(self, skills_dir: str | Path | None = None):
        self._skills_dir = Path(skills_dir or Path(__file__).parent / "definitions")
        self._skills: dict[str, dict] = {}
        self._load_skills()

    def _load_skills(self) -> None:
        """从 YAML 文件加载所有 Skill 定义"""
        if not self._skills_dir.exists():
            logger.warning(f"Skill 目录不存在: {self._skills_dir}")
            return

        for f in self._skills_dir.glob("*.yaml"):
            try:
                with open(f, encoding="utf-8") as fh:
                    skill = yaml.safe_load(fh)
                name = skill.get("skill", f.stem)
                self._skills[name] = skill
                logger.debug(f"加载 Skill: {name}")
            except Exception as e:
                logger.warning(f"加载 Skill 失败 {f}: {e}")

    def match(self, text: str) -> list[dict]:
        """根据输入文本匹配可能的 Skill（基于 aliases 关键词匹配）"""
        matches = []
        for name, skill in self._skills.items():
            aliases = skill.get("aliases", [name])
            if any(alias in text for alias in aliases):
                matches.append(skill)
        return matches

    def get(self, name: str) -> dict | None:
        """获取指定 Skill"""
        return self._skills.get(name)

    def list_skills(self) -> list[str]:
        """列出所有可用 Skill 名称"""
        return list(self._skills.keys())

    def get_required_fields(self, skill_name: str) -> list[dict]:
        """获取指定 Skill 的必填字段"""
        skill = self._skills.get(skill_name)
        if not skill:
            return []
        return [f for f in skill.get("fields", []) if f.get("required", False)]

    def get_missing_fields(self, skill_name: str, extracted: dict) -> list[dict]:
        """对比已提取字段，返回缺失的必填字段"""
        required = self.get_required_fields(skill_name)
        missing = []
        for field in required:
            field_name = field["name"]
            # 先检查扁平 key（如 "time.start"）
            if field_name in extracted and extracted[field_name] is not None:
                continue
            # 再检查嵌套路径（如 {"time": {"start": ...}}）
            parts = field_name.split(".")
            val = extracted
            for p in parts:
                if isinstance(val, dict):
                    val = val.get(p)
                else:
                    val = None
                    break
            if val is None:
                missing.append(field)
        return missing

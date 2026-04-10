"""Skill 元数据校验器 — 定义、校验、初始化 meta 字段"""

import re
import warnings
from datetime import datetime
from pathlib import Path

import yaml
from loguru import logger

# 常量
VALID_STATUSES = {"applied", "dry-run", "reverted"}
VERSION_PATTERN = re.compile(r"^\d+\.\d+$")
ISO8601_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")


class MetaValidator:
    """Skill YAML meta 字段校验器"""

    REQUIRED_FIELDS = ["version", "created_at", "updated_at", "model", "source_corpus", "incremental"]

    def validate(self, meta: dict) -> list[str]:
        """
        校验 meta 结构，返回错误列表。
        
        Returns:
            空列表表示校验通过。
        """
        errors = []

        for field in self.REQUIRED_FIELDS:
            if field not in meta:
                errors.append(f"缺少必填字段: meta.{field}")

        if meta.get("version") and not VERSION_PATTERN.match(meta["version"]):
            errors.append(f"version 格式错误: 应为 'major.minor' (如 1.0)，实际: {meta['version']}")

        for time_field in ["created_at", "updated_at"]:
            if meta.get(time_field) and not ISO8601_PATTERN.match(meta[time_field]):
                errors.append(f"{time_field} 格式错误: 应为 ISO 8601，实际: {meta[time_field]}")

        for i, entry in enumerate(meta.get("incremental", [])):
            status = entry.get("status", "")
            if status not in VALID_STATUSES:
                errors.append(f"incremental[{i}].status 非法值: {status}，应为 {VALID_STATUSES}")

        return errors


def init_meta(skill_name: str, corpus_info: list[dict] | None = None) -> dict:
    """
    初始化 meta 结构。
    
    Args:
        skill_name: Skill 名称
        corpus_info: 训练来源语料列表 [{"name": "...", "path": "...", "type": "..."}]
    """
    now = datetime.now().isoformat()
    return {
        "version": "1.0",
        "created_at": now,
        "updated_at": now,
        "model": "",
        "source_corpus": corpus_info or [],
        "incremental": [],
    }


def validate_meta(meta_dict: dict) -> bool:
    """校验 meta，失败时抛出 ValueError"""
    validator = MetaValidator()
    errors = validator.validate(meta_dict)
    if errors:
        raise ValueError(f"meta 校验失败: {', '.join(errors)}")
    return True


def load_skill(skill_path: str | Path) -> dict:
    """
    读取 Skill YAML，自动检测 meta 是否存在。
    
    若 meta 缺失则初始化并返回 warning。
    """
    path = Path(skill_path)
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    if "meta" not in data:
        warnings.warn(f"Skill '{path.stem}' 缺少 meta 字段，已自动初始化")
        data["meta"] = init_meta(path.stem)

    return data


def save_skill(skill_path: str | Path, skill_data: dict):
    """保存 Skill YAML，确保 meta 和 fields 分别独立序列化"""
    path = Path(skill_path)
    now = datetime.now().isoformat()

    # 更新 updated_at
    if "meta" in skill_data:
        skill_data["meta"]["updated_at"] = now

    # 确保 meta 和 fields 的顺序
    ordered = {}
    if "skill" in skill_data:
        ordered["skill"] = skill_data["skill"]
    if "alias" in skill_data:
        ordered["alias"] = skill_data["alias"]
    if "meta" in skill_data:
        ordered["meta"] = skill_data["meta"]
    # 保留其他顶层字段
    for k, v in skill_data.items():
        if k not in ordered and k not in ("fields",):
            ordered[k] = v
    if "fields" in skill_data:
        ordered["fields"] = skill_data["fields"]

    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(ordered, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    logger.info(f"Skill 已保存: {path}")

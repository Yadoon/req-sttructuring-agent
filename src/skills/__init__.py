"""Skill schema management and matching."""

from __future__ import annotations

from pathlib import Path

import yaml
from loguru import logger


class SkillManager:
    def __init__(self, skills_dir: str | Path | None = None):
        self._skills_dir = Path(skills_dir or Path(__file__).parent / "definitions")
        self._skills: dict[str, dict] = {}
        self._protocols: dict[str, dict] = {}
        self._load_skills()

    def _load_skills(self) -> None:
        if not self._skills_dir.exists():
            logger.warning(f"Skill directory not found: {self._skills_dir}")
            return

        skill_files = sorted(self._skills_dir.glob("*.yaml"))
        protocol_file = self._skills_dir / "protocols.yaml"
        if protocol_file.exists():
            skill_files = [protocol_file] + [f for f in skill_files if f != protocol_file]

        for path in skill_files:
            try:
                with open(path, encoding="utf-8") as fh:
                    data = yaml.safe_load(fh) or {}
                if not isinstance(data, dict):
                    logger.warning(f"Skipping non-dict YAML: {path}")
                    continue
                if path.stem == "protocols":
                    self._load_protocols(data)
                    logger.debug(f"Loaded protocol definitions: {path}")
                    continue

                name = data.get("skill", path.stem)
                self._apply_protocol_defaults(name, data)
                self._skills[name] = data
                logger.debug(f"Loaded skill: {name}")
            except Exception as e:
                logger.warning(f"Failed to load skill file {path}: {e}")

    def _load_protocols(self, protocols: dict) -> None:
        self._protocols = {}
        for skill_name, spec in (protocols.get("skills") or {}).items():
            if isinstance(spec, dict):
                self._protocols[skill_name] = spec

    def _apply_protocol_defaults(self, name: str, skill: dict) -> None:
        protocol = self._protocols.get(name)
        if not protocol:
            return
        skill["target_schema"] = protocol.get("target_schema", "RequirementDocument")
        skill["question_order"] = protocol.get("question_order", [])
        skill["required_groups"] = protocol.get("required_groups", [])
        skill["field_strategy"] = protocol.get("field_strategy", {})
        skill["protocol_aliases"] = protocol.get("aliases", [])

    def reload(self) -> None:
        self._skills.clear()
        self._protocols.clear()
        self._load_skills()

    def get_protocol(self, skill_name: str) -> dict:
        return self._protocols.get(skill_name, {})

    def match(self, text: str) -> list[dict]:
        matches = []
        for name, skill in self._skills.items():
            aliases = skill.get("aliases", [name]) + skill.get("protocol_aliases", [])
            if any(alias and alias in text for alias in aliases):
                matches.append(skill)
        return matches

    def get(self, name: str) -> dict | None:
        return self._skills.get(name)

    def list_skills(self) -> list[str]:
        return list(self._skills.keys())

    def get_required_fields(self, skill_name: str) -> list[dict]:
        skill = self._skills.get(skill_name)
        if not skill:
            return []
        return [f for f in skill.get("fields", []) if f.get("required", False)]

    def get_missing_fields(self, skill_name: str, extracted: dict) -> list[dict]:
        required = self.get_required_fields(skill_name)
        missing = []
        for field in required:
            field_name = field["name"]
            if field_name in extracted and extracted[field_name] is not None:
                continue
            parts = field_name.split(".")
            val = extracted
            for part in parts:
                if isinstance(val, dict):
                    val = val.get(part)
                else:
                    val = None
                    break
            if val is None:
                missing.append(field)
        return missing


__all__ = ["SkillManager"]

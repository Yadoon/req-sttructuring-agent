"""Skill schema management and matching."""

from __future__ import annotations

from pathlib import Path

import yaml
from loguru import logger


class SkillManager:
    def __init__(self, skills_dir: str | Path | None = None, disabled_skills: list[str] | None = None):
        self._skills_dir = Path(skills_dir or Path(__file__).parent / "definitions")
        self._disabled_skills = set(disabled_skills or [])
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
                if name in self._disabled_skills:
                    logger.debug(f"Skipping disabled skill: {name}")
                    continue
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
        scored = self._score_skills(text)
        return [skill for _, skill in scored]

    def best_match(self, text: str, min_score: int = 12, min_margin: int = 3) -> dict | None:
        scored = self._score_skills(text)
        if not scored:
            return None
        top_score = scored[0][0]
        second_score = scored[1][0] if len(scored) > 1 else 0
        if top_score < min_score or top_score - second_score < min_margin:
            return None
        return scored[0][1]

    def suggest_skill(self, text: str, min_score: int = 12, min_margin: int = 3) -> dict | None:
        scored = self._score_skills(text)
        if not scored:
            return None
        top_score = scored[0][0]
        second_score = scored[1][0] if len(scored) > 1 else 0
        if top_score < min_score or top_score - second_score < min_margin:
            return None
        skill = scored[0][1]
        return {
            "skill": skill["skill"],
            "score": top_score,
            "matched_aliases": self._matched_aliases(text, skill),
            "skill_spec": skill,
        }

    def get(self, name: str) -> dict | None:
        if name in self._disabled_skills:
            return None
        return self._skills.get(name)

    def list_skills(self) -> list[str]:
        return [name for name in self._skills.keys() if name not in self._disabled_skills]

    def get_required_fields(self, skill_name: str) -> list[dict]:
        skill = self._skills.get(skill_name)
        if not skill:
            return []
        return [f for f in skill.get("fields", []) if f.get("required", False)]

    def get_pending_items(self, skill_name: str, extracted: dict) -> list[dict]:
        required = self.get_required_fields(skill_name)
        pending_items = []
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
                pending_items.append(self._to_pending_item(field))
        return pending_items

    def _to_pending_item(self, field: dict) -> dict:
        path = field.get("name") or field.get("path") or "unknown"
        reason = field.get("ask") or field.get("pitfall") or "Missing required field"
        quality = field.get("quality", "clear")
        pending_item = {
            "path": path,
            "status": field.get("status", "missing"),
            "reason": reason,
            "priority": field.get("priority", "high" if field.get("required", False) else "medium"),
            "source": field.get("source", "extraction"),
            "quality": quality,
            "details": field.get("details", []),
            "blocking_by": field.get("blocking_by", []),
        }
        if "current" in field:
            pending_item["current"] = field.get("current")
        if "incoming" in field:
            pending_item["incoming"] = field.get("incoming")
        return pending_item

    def _score_match(self, text: str, aliases: list[str]) -> int:
        score = 0
        for alias in aliases:
            if not alias:
                continue
            if text == alias:
                score += 100
            elif alias in text:
                score += (10 + len(alias)) * max(1, text.count(alias))
            elif text in alias:
                score += 5 + len(text)
        return score

    def _matched_aliases(self, text: str, skill: dict) -> list[str]:
        aliases = skill.get("aliases", [skill["skill"]]) + skill.get("protocol_aliases", [])
        return [alias for alias in aliases if alias and (text == alias or alias in text or text in alias)]

    def _score_skills(self, text: str) -> list[tuple[int, dict]]:
        scored: list[tuple[int, dict]] = []
        for name, skill in self._skills.items():
            if name in self._disabled_skills:
                continue
            aliases = skill.get("aliases", [name]) + skill.get("protocol_aliases", [])
            score = self._score_match(text, aliases)
            if score > 0:
                scored.append((score, skill))
        scored.sort(key=lambda item: (item[0], -len(item[1].get("fields", []))), reverse=True)
        return scored


__all__ = ["SkillManager"]

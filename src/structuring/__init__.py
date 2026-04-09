"""AI 结构化提取引擎 — 多轮对话补全缺失字段"""

from loguru import logger


class StructuringEngine:
    """
    核心结构化引擎。
    接收自然语言输入 → 匹配 Skill → 检索历史案例 → 提取字段 → 反问缺失项。
    """

    def __init__(self, skill_manager, retriever, ai_client, config: dict | None = None):
        self._skills = skill_manager
        self._retriever = retriever
        self._ai = ai_client
        cfg = config or {}
        self._max_rounds = cfg.get("max_rounds", 5)

    def process(self, user_input: str) -> dict:
        """
        处理策划输入，返回结构化结果。

        Returns:
            {
                "matched_skills": [...],
                "extracted_fields": {...},
                "missing_fields": [...],
                "similar_cases": [...],
                "structured_card": {...},
                "status": "complete" | "need_more_info",
            }
        """
        # 1. 匹配 Skill
        matched = self._skills.match(user_input)
        if not matched:
            return {
                "matched_skills": [],
                "status": "no_skill_matched",
                "message": "未识别到活动类型，请描述更多细节",
            }

        skill = matched[0]
        skill_name = skill["skill"]
        logger.info(f"匹配到 Skill: {skill_name}")

        # 2. 检索历史案例
        similar = self._retriever.search(user_input, activity_type=skill_name)

        # 3. AI 提取结构化字段
        extracted = self._extract_fields(user_input, skill, similar)

        # 4. 检查缺失字段
        missing = self._skills.get_missing_fields(skill_name, extracted)

        status = "complete" if not missing else "need_more_info"

        return {
            "matched_skills": [skill_name],
            "extracted_fields": extracted,
            "missing_fields": missing,
            "similar_cases": similar,
            "structured_card": extracted if status == "complete" else None,
            "status": status,
        }

    def _extract_fields(
        self, text: str, skill: dict, similar_cases: list[dict]
    ) -> dict:
        """调用 AI 从自然语言中提取结构化字段"""
        # TODO: 构建 prompt + 调用 AI
        # 包含: skill schema 定义 + 历史案例参考 + 用户输入
        logger.debug("AI 结构化提取 (待实现)")
        return {}

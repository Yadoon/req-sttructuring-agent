"""AI 结构化提取引擎 — 多轮对话补全缺失字段"""

from loguru import logger

from structuring.prompt import build_extraction_prompt, build_refine_prompt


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
        # 1. 匹配 Skill (按别名长度降序，优先匹配更具体的 skill)
        matched = self._skills.match(user_input)
        if not matched:
            # 关键词匹配失败 → 调用 LLM 分析意图
            logger.info("关键词匹配失败，使用 LLM 分析意图...")
            matched = self._match_by_llm(user_input)
            if not matched:
                return {
                    "matched_skills": [],
                    "status": "no_skill_matched",
                    "message": "未识别到活动类型，请描述更多细节",
                }
        
        # 按别名匹配长度排序，优先选择更具体的 skill
        matched.sort(key=lambda s: max(len(a) for a in s.get("aliases", [s["skill"]])), reverse=True)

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

    def refine(self, user_input: str, skill_name: str, extracted_so_far: dict) -> dict:
        """
        接收策划补充回答，更新已提取字段，重新检测缺失。

        Args:
            user_input: 策划的补充回答
            skill_name: 当前 skill 名称
            extracted_so_far: 已提取的字段

        Returns:
            同 process() 返回格式
        """
        skill = self._skills._skills.get(skill_name)
        if not skill:
            return {
                "matched_skills": [skill_name],
                "status": "error",
                "message": f"Skill '{skill_name}' 不存在",
            }

        missing = self._skills.get_missing_fields(skill_name, extracted_so_far)

        # 构建 refine prompt
        messages = build_refine_prompt(user_input, skill, extracted_so_far, missing)

        # AI 提取
        new_fields = self._ai.extract_json(messages)

        # 合并字段（新提取的覆盖旧值，但保留旧的非 null 值）
        merged = {**extracted_so_far}
        for k, v in new_fields.items():
            if v is not None:
                merged[k] = v

        # 重新检测缺失
        missing = self._skills.get_missing_fields(skill_name, merged)
        status = "complete" if not missing else "need_more_info"

        logger.info(f"refine 完成: 已提取 {len(merged)} 字段, 缺失 {len(missing)} 字段")

        return {
            "matched_skills": [skill_name],
            "extracted_fields": merged,
            "missing_fields": missing,
            "similar_cases": [],
            "structured_card": merged if status == "complete" else None,
            "status": status,
        }

    def _match_by_llm(self, user_input: str) -> list[dict]:
        """使用 LLM 分析用户意图，返回匹配的 Skill"""
        skill_names = self._skills.list_skills()
        skill_aliases = {}
        for name, skill in self._skills._skills.items():
            skill_aliases[name] = skill.get("aliases", [name])

        prompt = (
            f"你是一个游戏活动策划意图分析助手。\n\n"
            f"当前支持的活动类型:\n"
            + "\n".join(f"- {name}: 别名={aliases}" for name, aliases in skill_aliases.items())
            + f"\n\n用户的描述:\n{user_input}\n\n"
            f"请判断用户的描述最接近哪种活动类型。只返回最匹配的一个活动类型名称（使用上面列出的名称，不要别名）。\n"
            f"如果完全无法判断，返回 null。\n\n"
            f"只返回活动类型名称或 null，不要额外解释。"
        )

        response = self._ai.chat([{"role": "user", "content": prompt}], temperature=0.1)
        response = response.strip()

        if response.lower() in ("null", "none", ""):
            logger.info("LLM 无法识别活动类型")
            return []

        matched_name = response.replace('"', '').replace("'", "")
        skill = self._skills._skills.get(matched_name)
        if skill:
            logger.info(f"LLM 匹配到 Skill: {matched_name}")
            return [skill]
        else:
            logger.warning(f"LLM 返回的 Skill 不存在: {matched_name}")
            return []

    def _extract_fields(
        self, text: str, skill: dict, similar_cases: list[dict]
    ) -> dict:
        """调用 AI 从自然语言中提取结构化字段"""
        messages = build_extraction_prompt(text, skill, similar_cases)
        extracted = self._ai.extract_json(messages)
        logger.info(f"AI 提取到 {len(extracted)} 个字段")
        return extracted

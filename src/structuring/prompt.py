"""结构化提取 Prompt 构建 — 组装 Skill schema + 历史案例 + 用户输入"""

import json
from loguru import logger


def build_extraction_prompt(
    user_input: str,
    skill: dict,
    similar_cases: list[dict] | None = None,
) -> list[dict]:
    """
    构建结构化提取的 messages（OpenAI chat format）。

    Args:
        user_input: 策划的自然语言描述
        skill: 匹配到的 Skill 定义（含 fields）
        similar_cases: 检索到的历史案例

    Returns:
        [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}]
    """
    system = _build_system_prompt(skill, similar_cases)
    user = _build_user_prompt(user_input, skill)

    logger.debug(f"构建 prompt: skill={skill.get('skill')}, cases={len(similar_cases or [])}")
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_refine_prompt(
    user_input: str,
    skill: dict,
    extracted_so_far: dict,
    missing_fields: list[dict],
) -> list[dict]:
    """
    构建补充信息的 prompt — 用于多轮对话场景。

    Args:
        user_input: 策划的补充回答
        skill: Skill 定义
        extracted_so_far: 已提取的字段
        missing_fields: 还缺失的字段列表
    """
    system = (
        "你是一个游戏策划需求结构化助手。\n"
        "用户正在补充之前遗漏的信息。请根据用户的回答，更新已有字段并提取新字段。\n\n"
        "已提取的字段:\n"
        f"```json\n{json.dumps(extracted_so_far, ensure_ascii=False, indent=2)}\n```\n\n"
        "仍缺失的字段:\n"
        + "\n".join(f"- {f['name']}: {f.get('ask', '')}" for f in missing_fields)
        + "\n\n"
        "请输出完整的 JSON 结果（合并已有字段 + 新提取的字段），格式同之前。"
    )

    user_msg = f"补充信息: {user_input}"

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_msg},
    ]


def _build_system_prompt(skill: dict, similar_cases: list[dict] | None) -> str:
    """构建 system prompt"""
    skill_name = skill.get("skill", "未知")
    fields = skill.get("fields", [])

    # 字段 schema 描述
    schema_lines = []
    for f in fields:
        req = "必填" if f.get("required") else "选填"
        line = f"  - {f['name']} ({f.get('type', 'string')}, {req}): {f.get('ask', '')}"
        if f.get("pitfall"):
            line += f"\n    ⚠️ {f['pitfall']}"
        schema_lines.append(line)

    schema_text = "\n".join(schema_lines)

    # 历史案例
    case_text = ""
    if similar_cases:
        case_parts = []
        for i, case in enumerate(similar_cases[:3], 1):
            case_parts.append(f"案例{i}: {case.get('text', '')[:500]}")
        case_text = (
            "\n## 历史相似案例（仅供参考）\n\n"
            + "\n\n".join(case_parts)
        )

    return (
        f"你是三国杀项目的策划需求结构化助手。\n"
        f"当前匹配的活动类型: {skill_name}\n\n"
        f"## 需要提取的字段\n\n"
        f"{schema_text}\n"
        f"{case_text}\n\n"
        f"## 输出要求\n\n"
        f"1. 从用户描述中尽可能提取上述字段\n"
        f"2. 输出纯 JSON，不要 markdown 包裹\n"
        f"3. 无法确定的字段设为 null\n"
        f"4. 字段名使用点号分隔的路径格式（如 time.start）作为 JSON key\n"
        f"5. 日期时间统一为 ISO 格式（YYYY-MM-DDTHH:mm:ss）\n"
    )


def _build_user_prompt(user_input: str, skill: dict) -> str:
    """构建 user prompt"""
    return (
        f"请从以下策划描述中提取结构化字段:\n\n"
        f"{user_input}\n\n"
        f"输出 JSON:"
    )

"""CLI 交互入口 — 终端多轮对话"""

import json
from datetime import datetime
from pathlib import Path

import yaml
from loguru import logger

from api.conversation import Conversation, ConversationState


def run_cli(conversation: Conversation, output_dir: str = "output"):
    """
    终端交互循环。

    流程: 输入描述 → 展示匹配 + 案例 + 提取 + 反问 → 补充 → ... → 确认 → 保存
    """
    print("\n" + "=" * 60)
    print("  策划需求结构化助手")
    print("  输入活动策划描述，我来帮你提取结构化需求")
    print("  输入 'quit' 退出")
    print("=" * 60 + "\n")

    while True:
        try:
            user_input = input("📝 请描述你的活动策划: " if conversation.round == 0 else "📝 补充信息: ")
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        user_input = user_input.strip()
        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("再见！")
            break

        result = conversation.handle_input(user_input)
        _display_result(result, conversation)

        if result["state"] == ConversationState.COMPLETE:
            card = result.get("structured_card") or conversation.extracted_fields
            if card:
                _confirm_and_save(card, conversation, output_dir)
            # 重置开始新对话
            print("\n" + "-" * 40)
            print("可以继续输入新的活动策划，或输入 'quit' 退出\n")
            conversation = Conversation(conversation._engine, conversation._max_rounds)


def _display_result(result: dict, conversation: Conversation):
    """格式化展示本轮结果"""
    print()

    # 首轮展示匹配结果 + 相似案例
    if conversation.round == 1 and result.get("similar_cases"):
        matched = result.get("extracted_fields", {})
        skills = conversation._skill_name
        if skills:
            print(f"🎯 匹配活动类型: {skills}")

        cases = result["similar_cases"]
        if cases:
            print(f"\n📚 找到 {len(cases)} 个相似历史案例:")
            for i, case in enumerate(cases[:3], 1):
                title = case.get("id") or case.get("metadata", {}).get("title", "未知")
                dist = case.get("distance")
                sim = f" (相似度: {1 - dist:.0%})" if dist is not None else ""
                print(f"   {i}. {title}{sim}")

    # 已提取字段
    extracted = result.get("extracted_fields", {})
    if extracted:
        print(f"\n✅ 已提取 {len(extracted)} 个字段:")
        for k, v in extracted.items():
            display_v = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)
            print(f"   {k}: {display_v}")

    # 缺失字段反问
    if result["state"] == ConversationState.NEED_MORE_INFO:
        print(f"\n{result['message']}")
    elif result["state"] == ConversationState.COMPLETE:
        print("\n🎉 " + result["message"])
    elif result["state"] == ConversationState.START:
        print(f"\n❓ {result['message']}")


def _confirm_and_save(card: dict, conversation: Conversation, output_dir: str):
    """展示完整卡片，确认后保存"""
    print("\n" + "=" * 60)
    print("  需求卡片预览")
    print("=" * 60)

    yaml_text = yaml.dump(card, allow_unicode=True, default_flow_style=False, sort_keys=False)
    print(yaml_text)

    try:
        confirm = input("是否保存？(y/n): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        confirm = "n"

    if confirm in ("y", "yes", ""):
        path = _save_card(card, conversation._skill_name, output_dir)
        print(f"\n💾 需求卡片已保存: {path}")
    else:
        print("已取消保存")


def _save_card(card: dict, skill_name: str | None, output_dir: str) -> str:
    """保存需求卡片为 YAML 文件"""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    skill = skill_name or "unknown"
    filename = f"{timestamp}_{skill}.yaml"
    filepath = out / filename

    full_card = {
        "skill": skill_name,
        "created_at": datetime.now().isoformat(),
        "fields": card,
    }

    with open(filepath, "w", encoding="utf-8") as f:
        yaml.dump(full_card, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    logger.info(f"需求卡片已保存: {filepath}")
    return str(filepath)

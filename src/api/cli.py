"""CLI entry point for the terminal-based multi-round conversation."""

import json
from datetime import datetime
from pathlib import Path

import yaml
from loguru import logger

from api.conversation import Conversation, ConversationState


def run_cli(conversation: Conversation, output_dir: str = "output"):
    """
    Terminal interactive loop.
    Flow: input description -> show matches + examples + extraction + follow-up -> refine -> ... -> confirm -> save
    """
    print("\n" + "=" * 60)
    print("  Requirement Structuring Assistant")
    print("  Enter an activity plan description and I will extract structured requirements.")
    print("  Type 'quit' to exit.")
    print("=" * 60 + "\n")

    while True:
        try:
            user_input = input("📝 Describe your activity plan: " if conversation.round == 0 else "📝 Add more details: ")
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        user_input = user_input.strip()
        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye.")
            break

        result = conversation.handle_input(user_input)
        _display_result(result, conversation)

        if result["state"] == ConversationState.COMPLETE:
            card = result.get("structured_card") or conversation.extracted_fields
            if card:
                _confirm_and_save(card, conversation, output_dir)
            print("\n" + "-" * 40)
            print("You can continue with a new activity plan, or type 'quit' to exit.\n")
            conversation = Conversation(conversation._engine, conversation._max_rounds)


def _display_result(result: dict, conversation: Conversation):
    """Format and display the current round result."""
    print()

    if conversation.round == 1 and result.get("similar_cases"):
        skills = conversation._skill_name
        if skills:
            print(f"🎯 Matched skill type: {skills}")

        cases = result["similar_cases"]
        if cases:
            print(f"\n📚 Found {len(cases)} similar historical cases:")
            for i, case in enumerate(cases[:3], 1):
                title = case.get("id") or case.get("metadata", {}).get("title", "unknown")
                dist = case.get("distance")
                sim = f" (similarity: {1 - dist:.0%})" if dist is not None else ""
                print(f"   {i}. {title}{sim}")

    extracted = result.get("extracted_fields", {})
    if extracted:
        print(f"\n✅ Extracted {len(extracted)} fields:")
        for k, v in extracted.items():
            display_v = json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)
            print(f"   {k}: {display_v}")

    if result["state"] == ConversationState.NEED_MORE_INFO:
        print(f"\n{result['message']}")
    elif result["state"] == ConversationState.COMPLETE:
        print("\n🎉 " + result["message"])
    elif result["state"] == ConversationState.START:
        print(f"\n❗ {result['message']}")


def _confirm_and_save(card: dict, conversation: Conversation, output_dir: str):
    """Display the final card and save it after confirmation."""
    print("\n" + "=" * 60)
    print("  Requirement Card Preview")
    print("=" * 60)

    yaml_text = yaml.dump(card, allow_unicode=True, default_flow_style=False, sort_keys=False)
    print(yaml_text)

    try:
        confirm = input("Save this card? (y/n): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        confirm = "n"

    if confirm in ("y", "yes", ""):
        path = _save_card(card, conversation._skill_name, output_dir)
        print(f"\n💾 Requirement card saved: {path}")
    else:
        print("Save canceled.")


def _save_card(card: dict, skill_name: str | None, output_dir: str) -> str:
    """Save the requirement card as a YAML file."""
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

    logger.info(f"Requirement card saved: {filepath}")
    return str(filepath)

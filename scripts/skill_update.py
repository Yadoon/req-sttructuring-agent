"""Skill 增量更新脚本 — 新增语料分析 + 字段追加 + 版本追踪"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from loguru import logger

# 项目路径
PROJECT_ROOT = Path(__file__).parent.parent
SKILLS_DIR = PROJECT_ROOT / "src" / "skills" / "definitions"
CONFIG_PATH = PROJECT_ROOT / "configs" / "config.yaml"


# ==========================================
# 6. 配置读取
# ==========================================

def load_config() -> dict:
    """读取 skill_update 配置"""
    import yaml
    if not CONFIG_PATH.exists():
        return {}
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    return config.get("skill_update", {})


def get_default_model() -> str:
    """获取默认 LLM 模型"""
    cfg = load_config()
    return cfg.get("default_model", "qwen3.5-flash")


def get_max_corpus_length() -> int:
    """获取语料截断长度"""
    cfg = load_config()
    return cfg.get("max_corpus_length", 3000)


def get_llm_retry_count() -> int:
    """获取 LLM 重试次数"""
    cfg = load_config()
    return cfg.get("llm_retry_count", 1)


# ==========================================
# 1. Meta 读写 (复用 meta_validator)
# ==========================================

def load_skill(skill_name: str) -> dict:
    """读取 Skill YAML"""
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from skills.meta_validator import load_skill as _load, save_skill as _save, init_meta, validate_meta
    skill_path = SKILLS_DIR / f"{skill_name}.yaml"
    if not skill_path.exists():
        print(f"错误: Skill 不存在: {skill_path}")
        sys.exit(1)
    return _load(skill_path)


def save_skill(skill_name: str, data: dict):
    """保存 Skill YAML"""
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from skills.meta_validator import save_skill as _save
    skill_path = SKILLS_DIR / f"{skill_name}.yaml"
    _save(skill_path, data)


# ==========================================
# 2. CLI 参数解析
# ==========================================

def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description="Skill 增量更新工具")
    parser.add_argument("skill_name", nargs="?", help="Skill 名 (不含 .yaml)")
    parser.add_argument("corpus_file", nargs="?", help="新增语料文件路径")
    parser.add_argument("--dry-run", action="store_true", help="预览变更但不写入")
    parser.add_argument("--auto-merge", action="store_true", help="跳过人工确认")
    parser.add_argument("--verbose", action="store_true", help="输出详细信息")
    parser.add_argument("--model", type=str, default=None, help="指定 LLM 模型")
    parser.add_argument("--show-meta", action="store_true", help="仅显示 meta 信息")
    parser.add_argument("--show-incremental", action="store_true", help="显示增量更新历史")
    return parser.parse_args()


def validate_args(args):
    """校验参数"""
    if args.show_meta or args.show_incremental:
        if not args.skill_name:
            print("错误: --show-meta/--show-incremental 需要指定 skill_name")
            sys.exit(1)
        if args.corpus_file:
            print("错误: --show-meta/--show-incremental 与 corpus_file 互斥")
            sys.exit(1)
        return

    if not args.skill_name:
        print("错误: 缺少必需参数 skill_name")
        print("用法: python skill_update.py <skill_name> <corpus_file> [选项]")
        sys.exit(1)

    if not args.corpus_file:
        print("错误: 缺少必需参数 corpus_file")
        print("用法: python skill_update.py <skill_name> <corpus_file> [选项]")
        sys.exit(1)

    if not Path(args.corpus_file).exists():
        print(f"错误: 语料文件不存在: {args.corpus_file}")
        sys.exit(1)


# ==========================================
# 2.3-2.4 查询功能
# ==========================================

def show_meta(skill_name: str):
    """显示 Skill meta 信息"""
    data = load_skill(skill_name)
    meta = data.get("meta", {})
    print(f"\nSkill: {skill_name}")
    print(f"  版本: {meta.get('version', 'N/A')}")
    print(f"  创建: {meta.get('created_at', 'N/A')}")
    print(f"  更新: {meta.get('updated_at', 'N/A')}")
    print(f"  模型: {meta.get('model', 'N/A')}")
    print(f"  训练语料: {len(meta.get('source_corpus', []))} 份")
    for c in meta.get("source_corpus", []):
        print(f"    - {c.get('name')} ({c.get('type', '未知')})")
    print(f"  增量更新: {len(meta.get('incremental', []))} 次")


def show_incremental(skill_name: str):
    """显示增量更新历史"""
    data = load_skill(skill_name)
    meta = data.get("meta", {})
    incrementals = meta.get("incremental", [])
    if not incrementals:
        print(f"\nSkill: {skill_name} — 无增量更新记录")
        return

    print(f"\nSkill: {skill_name} — 增量更新历史")
    for i, entry in enumerate(incrementals):
        status_icon = "[applied]" if entry.get("status") == "applied" else f"[{entry.get('status')}]"
        print(f"\n  {i + 1}. {status_icon} v{entry.get('version')} | {entry.get('date', 'N/A')}")
        print(f"     语料: {entry.get('corpus')}")
        print(f"     新增: {entry.get('added_fields', [])}")
        if entry.get("modified_fields"):
            print(f"     修改: {entry['modified_fields']}")
        if entry.get("reason"):
            print(f"     原因: {entry['reason']}")


# ==========================================
# 3. 语料处理与 LLM
# ==========================================

def read_corpus(corpus_file: str, max_length: int = 3000, verbose: bool = False) -> str:
    """读取语料文件，超长时截断"""
    path = Path(corpus_file)
    content = path.read_text(encoding="utf-8")
    if len(content) > max_length:
        if verbose:
            print(f"  语料截断: {len(content)} -> {max_length} 字符")
        content = content[:max_length]
    return content


def extract_existing_field_names(skill_data: dict) -> list[str]:
    """从 Skill YAML 提取字段名列表"""
    fields = skill_data.get("fields", [])
    return [f["name"] for f in fields if isinstance(f, dict) and "name" in f]


def build_incremental_prompt(existing_field_names: list[str], corpus_content: str) -> str:
    """构建增量分析的 LLM prompt"""
    return (
        f"你是一个游戏活动策划的字段分析专家。\n\n"
        f"## 现有 Skill 已包含的字段 (仅字段名)\n"
        f"{json.dumps(existing_field_names, ensure_ascii=False, indent=2)}\n\n"
        f"## 新增策划案语料\n"
        f"{corpus_content}\n\n"
        f"## 任务\n"
        f"1. 分析新语料中包含的活动概念/规则/配置项\n"
        f"2. 对比已有字段名，提取**未在已有字段中覆盖**的新概念\n"
        f"3. 为每个新增概念生成标准字段定义:\n"
        f"   - name: 点分路径格式 (如 reward.daily_limit)\n"
        f"   - required: true/false\n"
        f"   - type: string/integer/datetime/range/item_list\n"
        f"   - ask: 用于反问策划的中文问题\n"
        f"   - pitfall: (可选) 历史踩坑经验\n"
        f"4. 若发现已有字段需要修改 (如 ask 不准确)，也一并列出\n\n"
        f"## 输出格式 (严格 JSON)\n"
        f"{{\n"
        f'  "new_fields": [\n'
        f'    {{"name": "xxx", "required": false, "type": "string", "ask": "...", "pitfall": "..."}},\n'
        f"  ],\n"
        f'  "modified_fields": [\n'
        f'    {{"name": "xxx", "changes": {{"ask": "新的问题"}}}}\n'
        f"  ],\n"
        f'  "reason": "简述新增/修改了哪些概念及原因"\n'
        f"}}\n\n"
        f"只输出 JSON，不要额外解释。"
    )


def call_llm(prompt: str, model: str | None = None, retry: int = 1):
    """调用 LLM，失败时重试"""
    import re
    from openai import OpenAI

    if not model:
        model = get_default_model()

    # 从 config.yaml 获取 API 配置
    import yaml
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    ai_cfg = config.get("ai", {})
    provider_cfg = ai_cfg.get("providers", {}).get(ai_cfg.get("provider", "qwen"), {})
    api_key = provider_cfg.get("api_key", "")
    if api_key.startswith("${") and api_key.endswith("}"):
        api_key = os.environ.get(api_key[2:-1], "")
    base_url = provider_cfg.get("base_url", "")

    client = OpenAI(api_key=api_key, base_url=base_url)

    for attempt in range(retry + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.warning(f"LLM 调用失败 (尝试 {attempt + 1}/{retry + 1}): {e}")
            if attempt < retry:
                time.sleep(2)
            else:
                print(f"错误: LLM 调用失败: {e}")
                sys.exit(2)

    return ""


def parse_llm_response(response_text: str, retry: int = 1) -> dict:
    """解析 LLM 响应为 {new_fields, modified_fields, reason}"""
    text = response_text.strip()

    # 去掉 markdown 包裹
    for prefix in ["```json", "```"]:
        if text.startswith(prefix):
            text = text[len(prefix):]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        result = json.loads(text)
        # 确保字段存在
        result.setdefault("new_fields", [])
        result.setdefault("modified_fields", [])
        result.setdefault("reason", "")
        return result
    except json.JSONDecodeError:
        if retry > 0:
            logger.warning("LLM JSON 解析失败，重试...")
            return parse_llm_response(response_text, retry=0)
        print(f"错误: LLM 响应无法解析为 JSON: {text[:200]}")
        sys.exit(2)


# ==========================================
# 4. 变更预览与应用
# ==========================================

def print_diff_preview(diff_result: dict, verbose: bool = False):
    """输出变更预览"""
    new_fields = diff_result.get("new_fields", [])
    modified = diff_result.get("modified_fields", [])

    print(f"\n{'=' * 60}")
    print("  变更预览")
    print(f"{'=' * 60}")

    if new_fields:
        print(f"\n  新增字段 ({len(new_fields)} 个):")
        for f in new_fields:
            req = "必填" if f.get("required") else "选填"
            print(f"    + {f['name']} ({req}, {f.get('type', 'string')}): {f.get('ask', '')}")
            if f.get("pitfall") and verbose:
                print(f"      ⚠️ {f['pitfall']}")

    if modified:
        print(f"\n  修改字段 ({len(modified)} 个):")
        for m in modified:
            print(f"    ~ {m['name']}")
            if verbose and m.get("changes"):
                for k, v in m["changes"].items():
                    print(f"      {k}: {v}")

    # 估算 token
    token_estimate = len(diff_result.get("reason", "")) // 2 + len(new_fields) * 50
    print(f"\n  估算: 约 {token_estimate} tokens 新增")

    if not new_fields and not modified:
        print("\n  无变更")


def confirm_changes() -> bool:
    """等待用户确认"""
    try:
        answer = input("\n是否应用以上变更？(y/n): ").strip().lower()
        return answer in ("y", "yes", "")
    except (EOFError, KeyboardInterrupt):
        return False


def apply_new_fields(skill_data: dict, new_fields: list[dict]):
    """追加新字段"""
    skill_data.setdefault("fields", []).extend(new_fields)


def apply_modified_fields(skill_data: dict, modified_fields: list[dict]):
    """修改已有字段"""
    for mod in modified_fields:
        name = mod.get("name")
        changes = mod.get("changes", {})
        for field in skill_data.get("fields", []):
            if field.get("name") == name:
                field.update(changes)
                break


def mark_deprecated_fields(skill_data: dict, deprecated_names: list[str]):
    """标记废弃字段"""
    for f in skill_data.get("fields", []):
        if f.get("name") in deprecated_names:
            f["deprecated"] = True


def bump_version(meta: dict) -> str:
    """版本号 minor +1"""
    ver = meta.get("version", "1.0")
    parts = ver.split(".")
    major = int(parts[0]) if len(parts) >= 1 else 1
    minor = int(parts[1]) + 1 if len(parts) >= 2 else 1
    new_ver = f"{major}.{minor}"
    meta["version"] = new_ver
    return new_ver


def build_incremental_entry(version: str, corpus_file: str, diff_result: dict, model: str, status: str, reason: str = "") -> dict:
    """构建 incremental 记录"""
    return {
        "version": version,
        "date": datetime.now().isoformat(),
        "corpus": Path(corpus_file).name,
        "corpus_path": corpus_file,
        "model": model,
        "diff_summary": reason or f"分析 {Path(corpus_file).name}",
        "added_fields": [f["name"] for f in diff_result.get("new_fields", [])],
        "modified_fields": [m["name"] for m in diff_result.get("modified_fields", [])],
        "deprecated_fields": [],
        "status": status,
        "reason": reason,
    }


# ==========================================
# 5. 文件锁与主流程
# ==========================================

def acquire_lock(skill_name: str) -> bool:
    """获取文件锁"""
    lock_path = SKILLS_DIR / f"{skill_name}.lock"
    if lock_path.exists():
        # 检查锁是否过期 (5 分钟)
        try:
            lock_time = float(lock_path.read_text())
            if time.time() - lock_time > 300:
                lock_path.unlink()
            else:
                return False
        except (ValueError, OSError):
            lock_path.unlink()
    lock_path.write_text(str(time.time()))
    return True


def release_lock(skill_name: str):
    """释放文件锁"""
    lock_path = SKILLS_DIR / f"{skill_name}.lock"
    if lock_path.exists():
        lock_path.unlink()


# ==========================================
# 主流程
# ==========================================

def run_update(skill_name: str, corpus_file: str, dry_run: bool = False, auto_merge: bool = False, verbose: bool = False, model: str | None = None):
    """
    完整增量更新流程。
    
    Returns:
        退出码
    """
    if not acquire_lock(skill_name):
        print("错误: 该 Skill 正在被其他进程更新，请稍后再试")
        return 1

    try:
        # 1. 读取现有 Skill
        print(f"  1. 读取 Skill: {skill_name}")
        skill_data = load_skill(skill_name)
        meta = skill_data.setdefault("meta", {
            "version": "1.0",
            "created_at": datetime.now().isoformat(),
            "source_corpus": [],
            "incremental": [],
        })

        # 2. 读取语料
        print(f"  2. 读取语料: {corpus_file}")
        max_len = get_max_corpus_length()
        corpus_content = read_corpus(corpus_file, max_length=max_len, verbose=verbose)

        # 3. 提取字段名
        print(f"  3. 已有字段: {len(skill_data.get('fields', []))} 个")
        existing_names = extract_existing_field_names(skill_data)

        # 4. LLM 分析
        print(f"  4. LLM 增量分析...")
        prompt = build_incremental_prompt(existing_names, corpus_content)
        if verbose:
            print(f"  Prompt 长度: {len(prompt)} 字符")

        response = call_llm(prompt, model=model or get_default_model())
        diff_result = parse_llm_response(response, retry=get_llm_retry_count())
        print(f"  5. 分析完成: {len(diff_result.get('new_fields', []))} 新增, {len(diff_result.get('modified_fields', []))} 修改")

        # 检查是否有变更
        if not diff_result.get("new_fields") and not diff_result.get("modified_fields"):
            print("\n  无需更新: LLM 未发现新字段")
            return 4

        # 预览
        print_diff_preview(diff_result, verbose=verbose)

        # Dry-run: 输出预览后退出
        if dry_run:
            print(f"\n  [dry-run] 变更未应用")
            # 仍记录 dry-run 记录
            entry = build_incremental_entry(
                meta.get("version", "1.0"), corpus_file, diff_result,
                model or get_default_model(), "dry-run", diff_result.get("reason", "")
            )
            meta.setdefault("incremental", []).insert(0, entry)
            # 不保存，只更新内存中的 meta
            return 0

        # 确认
        if not auto_merge:
            if not confirm_changes():
                print("  已取消")
                return 0

        # 应用变更
        print(f"\n  6. 应用变更...")
        apply_new_fields(skill_data, diff_result.get("new_fields", []))
        apply_modified_fields(skill_data, diff_result.get("modified_fields", []))

        # 更新版本
        new_version = bump_version(meta)
        meta["updated_at"] = datetime.now().isoformat()
        if model:
            meta["model"] = model

        # 记录 incremental
        entry = build_incremental_entry(
            new_version, corpus_file, diff_result,
            model or get_default_model(), "applied", diff_result.get("reason", "")
        )
        meta.setdefault("incremental", []).insert(0, entry)

        # 保存
        save_skill(skill_name, skill_data)
        print(f"  7. Skill 已更新: v{new_version}")
        return 0

    finally:
        release_lock(skill_name)


# ==========================================
# 入口
# ==========================================

def main():
    args = parse_args()
    validate_args(args)

    if args.show_meta:
        show_meta(args.skill_name)
        sys.exit(0)

    if args.show_incremental:
        show_incremental(args.skill_name)
        sys.exit(0)

    exit_code = run_update(
        skill_name=args.skill_name,
        corpus_file=args.corpus_file,
        dry_run=args.dry_run,
        auto_merge=args.auto_merge,
        verbose=args.verbose,
        model=args.model,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()

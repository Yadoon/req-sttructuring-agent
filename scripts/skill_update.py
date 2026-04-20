"""Skill 增量更新脚本 — 新增语料分析 + 字段追加 + 版本追踪 (使用 DashScope)"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import dashscope
from dashscope import Generation
from loguru import logger

# 项目路径
PROJECT_ROOT = Path(__file__).parent.parent
SKILLS_DIR = PROJECT_ROOT / "src" / "skills" / "definitions"
CONFIG_PATH = PROJECT_ROOT / "configs" / "config.yaml"


def load_config() -> dict:
    """读取 skill_update 配置"""
    import yaml
    if not CONFIG_PATH.exists():
        return {}
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    return config.get("skill_update", {})

def get_default_model() -> str:
    return load_config().get("default_model", "qwen-plus")

def get_max_corpus_length() -> int:
    return load_config().get("max_corpus_length", 3000)

def get_llm_retry_count() -> int:
    return load_config().get("llm_retry_count", 1)

def get_api_key() -> str:
    import re
    import yaml
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    ai_cfg = config.get("ai", {})
    provider_cfg = ai_cfg.get("providers", {}).get(ai_cfg.get("provider", "qwen"), {})
    api_key = provider_cfg.get("api_key", "")
    if api_key.startswith("${") and api_key.endswith("}"):
        env_name = api_key[2:-1]
        api_key = os.environ.get(env_name, "")
    return api_key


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
        sys.exit(1)
    if not args.corpus_file:
        print("错误: 缺少必需参数 corpus_file")
        sys.exit(1)
    if not Path(args.corpus_file).exists():
        print(f"错误: 语料文件不存在: {args.corpus_file}")
        sys.exit(1)


# ==========================================
# 2.3-2.4 查询功能
# ==========================================

def show_meta(skill_name: str):
    data = load_skill(skill_name)
    meta = data.get("meta", {})
    print(f"\nSkill: {skill_name}")
    print(f"  版本: {meta.get('version', 'N/A')}")
    print(f"  创建: {meta.get('created_at', 'N/A')}")
    print(f"  更新: {meta.get('updated_at', 'N/A')}")
    print(f"  模型: {meta.get('model', 'N/A')}")
    print(f"  训练语料: {len(meta.get('source_corpus', []))} 份")

def show_incremental(skill_name: str):
    data = load_skill(skill_name)
    meta = data.get("meta", {})
    incrementals = meta.get("incremental", [])
    if not incrementals:
        print(f"\nSkill: {skill_name} — 无增量更新记录")
        return
    print(f"\nSkill: {skill_name} — 增量更新历史")
    for i, entry in enumerate(incrementals):
        print(f"  {i+1}. [{entry.get('status')}] v{entry.get('version')} | {entry.get('date', 'N/A')}")
        print(f"     语料: {entry.get('corpus')}")


# ==========================================
# 3. 语料处理与 LLM
# ==========================================

def read_corpus(corpus_file: str, max_length: int = 3000, verbose: bool = False) -> str:
    path = Path(corpus_file)
    content = path.read_text(encoding="utf-8")
    if len(content) > max_length:
        content = content[:max_length]
    return content

def extract_existing_field_names(skill_data: dict) -> list[str]:
    fields = skill_data.get("fields", [])
    return [f["name"] for f in fields if isinstance(f, dict) and "name" in f]

def build_incremental_prompt(existing_field_names: list[str], corpus_content: str) -> str:
    return (
        f"你是一个游戏活动策划的字段分析专家。\n\n"
        f"## 现有 Skill 已包含的字段 (仅字段名)\n"
        f"{json.dumps(existing_field_names, ensure_ascii=False, indent=2)}\n\n"
        f"## 新增策划案语料\n"
        f"{corpus_content}\n\n"
        f"## 任务\n"
        f"分析新语料并对比已有字段，提取新增或修改的字段定义。\n"
        f"输出严格 JSON，格式: {{\"new_fields\": [], \"modified_fields\": [], \"reason\": \"...\"}}\n"
    )

def call_llm(prompt: str, model: str | None = None, retry: int = 1):
    model = model or get_default_model()
    api_key = get_api_key()
    dashscope.api_key = api_key
    
    for attempt in range(retry + 1):
        try:
            response = Generation.call(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                result_format='message'
            )
            if response.status_code == 200:
                return response.output.choices[0].message.content
            else:
                raise RuntimeError(response.message)
        except Exception as e:
            logger.warning(f"LLM 失败: {e}")
            if attempt < retry: time.sleep(2)
            else:
                print(f"错误: LLM 调用失败: {e}")
                sys.exit(2)
    return ""

def parse_llm_response(response_text: str, retry: int = 1) -> dict:
    text = response_text.strip()
    if text.startswith("```json"): text = text[7:]
    if text.startswith("```"): text = text[3:]
    if text.endswith("```"): text = text[:-3]
    try:
        res = json.loads(text)
        res.setdefault("new_fields", [])
        res.setdefault("modified_fields", [])
        res.setdefault("reason", "")
        return res
    except json.JSONDecodeError:
        if retry > 0: return parse_llm_response(response_text, retry=0)
        sys.exit(2)


# ==========================================
# 4. 变更应用与合并
# ==========================================

def print_diff_preview(diff_result: dict, verbose: bool = False):
    print(f"\n{'='*60}\n  变更预览\n{'='*60}")
    for f in diff_result.get("new_fields", []):
        print(f"  + {f['name']} ({f.get('type', 'string')}): {f.get('ask')}")
    for f in diff_result.get("modified_fields", []):
        print(f"  ~ {f['name']}")

def confirm_changes() -> bool:
    try:
        return input("\n应用变更? (y/n): ").strip().lower() in ("y", "yes", "")
    except: return False

def apply_new_fields(skill_data, new_fields): skill_data.setdefault("fields", []).extend(new_fields)
def apply_modified_fields(skill_data, modified):
    for mod in modified:
        for f in skill_data.get("fields", []):
            if f.get("name") == mod["name"]: f.update(mod.get("changes", {}))
def mark_deprecated_fields(skill_data, deprecated_names):
    for field in skill_data.get("fields", []):
        if field.get("name") in deprecated_names:
            field["deprecated"] = True
def bump_version(meta: dict) -> str:
    parts = meta.get("version", "1.0").split("."); meta["version"] = f"{parts[0]}.{int(parts[1])+1}"; return meta["version"]
def build_incremental_entry(version, corpus_file, diff_result, model, status):
    return {
        "version": version, "date": datetime.now().isoformat(),
        "corpus": Path(corpus_file).name, "added_fields": [f["name"] for f in diff_result.get("new_fields", [])],
        "status": status
    }


# ==========================================
# 5. 流程与锁
# ==========================================

def acquire_lock(skill_name: str) -> bool:
    lock_path = SKILLS_DIR / f"{skill_name}.lock"
    if lock_path.exists(): return False
    lock_path.write_text(str(time.time()))
    return True
def release_lock(skill_name: str):
    p = SKILLS_DIR / f"{skill_name}.lock"
    if p.exists(): p.unlink()


def run_update(skill_name: str, corpus_file: str, dry_run: bool = False, auto_merge: bool = False, verbose: bool = False, model: str | None = None):
    if not acquire_lock(skill_name): print("错误: 锁定失败"); return 1
    try:
        print(f"1. 读取 Skill: {skill_name}")
        skill_data = load_skill(skill_name)
        meta = skill_data.setdefault("meta", {"version":"1.0", "source_corpus":[], "incremental":[]})
        
        print(f"2. 读取语料...")
        corpus = read_corpus(corpus_file, max_length=get_max_corpus_length())
        
        print("3. 提取字段...")
        existing = extract_existing_field_names(skill_data)
        
        print("4. LLM 分析...")
        prompt = build_incremental_prompt(existing, corpus)
        response = call_llm(prompt, model=model, retry=get_llm_retry_count())
        diff = parse_llm_response(response)
        
        if not diff["new_fields"] and not diff["modified_fields"]:
            print("无需更新"); return 4
            
        print_diff_preview(diff)
        
        if dry_run:
            print("[dry-run] 模拟结束"); return 0
            
        if not auto_merge and not confirm_changes():
            print("已取消"); return 0
            
        print("6. 应用变更...")
        apply_new_fields(skill_data, diff["new_fields"])
        apply_modified_fields(skill_data, diff["modified_fields"])
        
        meta["version"] = bump_version(meta)
        meta["model"] = model or get_default_model()
        meta["updated_at"] = datetime.now().isoformat()
        meta.setdefault("incremental", []).insert(0, build_incremental_entry(meta["version"], corpus_file, diff, meta["model"], "applied"))
        
        save_skill(skill_name, skill_data)
        print(f"7. 更新完成 v{meta['version']}")
        return 0
    finally:
        release_lock(skill_name)


if __name__ == "__main__":
    args = parse_args()
    validate_args(args)
    if args.show_meta: show_meta(args.skill_name); sys.exit(0)
    if args.show_incremental: show_incremental(args.skill_name); sys.exit(0)
    
    code = run_update(args.skill_name, args.corpus_file, args.dry_run, args.auto_merge, args.verbose, args.model)
    sys.exit(code)

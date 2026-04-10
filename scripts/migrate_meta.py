"""迁移脚本 — 为现有 Skill YAML 批量补充 meta 字段"""

import sys
import warnings
from pathlib import Path
from datetime import datetime
import yaml

PROJECT_ROOT = Path(__file__).parent.parent
SKILLS_DIR = PROJECT_ROOT / "src" / "skills" / "definitions"


def migrate_skill(skill_path: Path) -> bool:
    """为单个 Skill 补充 meta 字段"""
    with open(skill_path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    if "meta" in data:
        print(f"  跳过: {skill_path.name} (已有 meta)")
        return False

    # 初始化 meta
    now = datetime.now().isoformat()
    data["meta"] = {
        "version": "1.0",
        "created_at": now,
        "updated_at": now,
        "model": "" if not data.get("model") else data["model"],
        "source_corpus": [],
        "incremental": [],
    }

    # 排序写入
    ordered = {}
    if "skill" in data:
        ordered["skill"] = data["skill"]
    if "alias" in data:
        ordered["alias"] = data["alias"]
    ordered["meta"] = data["meta"]
    for k, v in data.items():
        if k not in ordered and k != "fields":
            ordered[k] = v
    if "fields" in data:
        ordered["fields"] = data["fields"]

    with open(skill_path, "w", encoding="utf-8") as f:
        yaml.dump(ordered, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

    print(f"  [OK] {skill_path.name}")
    return True


def main():
    """批量迁移所有 Skill"""
    if not SKILLS_DIR.exists():
        print(f"错误: 目录不存在: {SKILLS_DIR}")
        sys.exit(1)

    yaml_files = sorted(SKILLS_DIR.glob("*.yaml"))
    if not yaml_files:
        print("无 Skill 文件")
        sys.exit(0)

    print(f"发现 {len(yaml_files)} 个 Skill 文件")
    print("开始迁移...\n")

    migrated = 0
    for f in yaml_files:
        if migrate_skill(f):
            migrated += 1

    print(f"\n迁移完成: {migrated}/{len(yaml_files)} 个文件已更新")


if __name__ == "__main__":
    main()

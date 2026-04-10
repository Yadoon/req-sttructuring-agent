"""种子数据加载器 — 读取 Markdown 策划案，解析 frontmatter metadata"""

import re
from pathlib import Path

import yaml
from loguru import logger


def load_seed_files(seed_dir: str | Path) -> list[dict]:
    """
    读取 seed 目录下所有 .md 文件，解析 YAML frontmatter + 正文。

    返回:
        [{"id": "文件名", "text": "正文内容", "metadata": {"type": "礼包", ...}}, ...]
    """
    seed_path = Path(seed_dir)
    if not seed_path.exists():
        logger.warning(f"种子数据目录不存在: {seed_path}")
        return []

    chunks = []
    for f in sorted(seed_path.glob("*.md")):
        try:
            content = f.read_text(encoding="utf-8")
            metadata, body = _parse_frontmatter(content)
            chunk_id = f.stem  # 文件名作为 ID（去掉 .md）
            chunks.append({
                "id": chunk_id,
                "text": body.strip(),
                "metadata": metadata,
            })
            logger.debug(f"加载种子文件: {f.name} type={metadata.get('type', '未知')}")
        except Exception as e:
            logger.warning(f"加载种子文件失败 {f.name}: {e}")

    logger.info(f"共加载 {len(chunks)} 个种子文件")
    return chunks


def _parse_frontmatter(content: str) -> tuple[dict, str]:
    """
    解析 YAML frontmatter。

    返回: (metadata_dict, body_text)
    """
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)", content, re.DOTALL)
    if not match:
        return {}, content

    try:
        metadata = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        metadata = {}

    body = match.group(2)
    return metadata, body

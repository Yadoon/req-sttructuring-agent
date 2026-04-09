"""服务入口 — CLI / API"""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from loguru import logger


def load_config(path: str = "configs/config.yaml") -> dict:
    """加载 YAML 配置，支持 ${ENV_VAR} 环境变量替换"""
    load_dotenv()
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(
        r"\$\{(\w+)\}",
        lambda m: os.environ.get(m.group(1), ""),
        text,
    )
    return yaml.safe_load(text)


def main():
    """CLI 入口"""
    config = load_config()
    logger.info("req-structuring-agent 启动")
    logger.info(f"AI provider: {config['ai']['provider']}")
    logger.info(f"向量库: {config['vector_store']['type']}")

    # TODO: 初始化各组件 + 启动交互循环
    logger.info("系统初始化完成，等待输入...")


if __name__ == "__main__":
    main()

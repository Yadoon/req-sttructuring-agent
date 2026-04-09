# CLAUDE.md

## Project Overview

**req-structuring-agent** — 策划需求结构化助手。

面向游戏运营策划，通过 AI + RAG 将自然语言需求转为结构化需求卡片。核心流程：策划输入自然语言 → AI 识别活动类型 → 匹配 Skill schema → 向量检索历史策划案 → 提取结构化字段 + 反问缺失项 → 输出结构化需求卡片。

项目语言为中文 — 注释、文档、配置值、提交信息均使用中文。

## Architecture

```
Skill Schema (skills/)  →  Ingestion (ingestion/)  →  Retrieval (retrieval/)  →  Structuring (structuring/)  →  API (api/)
```

- **`src/skills/`** — 活动类型 Skill schema 定义（YAML），每种活动类型一个文件（礼包、充值、签到等），定义必填/可选字段、校验规则、历史 pitfall
- **`src/ingestion/`** — Confluence 文档采集 + 向量化入库管道，按"活动"粒度切分文档
- **`src/retrieval/`** — RAG 混合检索引擎（语义向量 + 活动类型/日期 keyword 过滤）
- **`src/structuring/`** — AI 结构化提取引擎，多轮对话补全缺失字段
- **`src/api/`** — 服务入口（CLI / FastAPI / Bot）

## Commands

```bash
# Setup
poetry install

# Run tests
poetry run pytest -v

# Start service
poetry run python -m api.main
```

## Configuration

- **`configs/config.yaml`** — 主配置：AI provider、向量库、Confluence 连接
- **`.env`** — API keys（`QWEN_API_KEY`、`CONFLUENCE_TOKEN` 等）

## Dependencies

- Python ^3.10, managed with Poetry
- ChromaDB (向量存储，Phase 1)
- OpenAI-compatible AI provider (Qwen/Claude/GPT-4o)
- Confluence API (文档采集)

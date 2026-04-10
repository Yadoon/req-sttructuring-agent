## Context

三国杀运营团队在 Confluence 上以自然语言撰写活动策划案（礼包、充值、签到等），开发和测试同学经常因需求中的隐含假设（时间歧义、缺少限购说明等）产生理解偏差，导致线上事故。

当前项目骨架已搭建完成：
- `src/skills/` — SkillManager 已实现关键词匹配 + 必填字段校验 + 缺失检测，内置 3 个 Skill schema（礼包/充值/签到）
- `src/retrieval/` — Retriever 骨架已写好 ChromaDB query 接口
- `src/structuring/` — StructuringEngine 骨架已定义核心 `process()` 流程
- `src/ingestion/` — 文档采集骨架
- `src/api/` — 配置加载骨架
- 依赖已安装: chromadb, openai, pyyaml, python-dotenv, loguru

需要将骨架代码补充为可运行的端到端流程。

## Goals / Non-Goals

**Goals:**
- 策划输入一段自然语言 → 系统输出结构化需求卡片（YAML/JSON）
- 自动识别活动类型并匹配对应 Skill schema
- 从历史策划案中检索相似案例，辅助字段推荐和 pitfall 提醒
- 多轮对话引导策划补全缺失的必填字段
- CLI 交互可用，内部试用

**Non-Goals:**
- Confluence 自动同步（Phase 2）
- Web UI / 飞书 Bot 集成（Phase 2）
- 自动生成 JIRA/Confluence 结构化页面（Phase 2）
- 多用户并发、权限管理
- Skill schema 自动进化（从历史修正中学习）

## Decisions

### 1. 向量库选择: ChromaDB（嵌入式）

**选择**: ChromaDB 嵌入式模式，本地文件持久化

**替代方案**:
- pgvector (PostgreSQL): 更适合生产环境，支持 SQL 联合查询，但需要运维 PostgreSQL 实例
- Milvus: 企业级向量库，功能强大但部署重

**理由**: Phase 1 目标是快速验证 RAG 效果。ChromaDB 零配置、`pip install` 即用、内置 embedding 模型。验证通过后 Phase 2 迁移到 pgvector。

### 2. AI Provider: OpenAI-compatible API (Qwen)

**选择**: 通过 openai SDK 调用 Qwen API（DashScope 兼容模式）

**替代方案**:
- Anthropic Claude: 能力更强，但延迟和成本较高
- 本地模型: 无 API 依赖，但需要 GPU 资源

**理由**: 复用 qa-ai-explorer 项目已有的 Qwen 配置，qwen3.5-flash 延迟低、成本低，结构化提取任务足够。通过 openai SDK 统一接口，切换 provider 只需改配置。

### 3. 数据入库策略: 手动导入 Markdown 文件

**选择**: Phase 1 手动从 Confluence 导出 Markdown → 放入 `data/seed/` → 运行入库脚本

**替代方案**:
- Confluence REST API 自动拉取: 功能完整但需要处理认证、分页、HTML→Markdown 转换
- 直接用 Confluence HTML: 噪声多，embedding 质量差

**理由**: 先用 20-30 个典型案例验证效果，避免在 API 集成上花时间。切分策略按"一个活动一个 chunk"，保留标题和活动类型 metadata。

### 4. 结构化提取: 单次 LLM 调用 + JSON schema 约束

**选择**: 构建包含 Skill schema + 历史案例 + 用户输入的 prompt，要求 LLM 直接输出 JSON

**替代方案**:
- 多步 chain（先分类、再提取、再校验）: 准确率可能更高，但延迟 3x
- Function calling / Tool use: 需要 provider 支持，兼容性不确定

**理由**: qwen3.5-flash 对结构化 JSON 输出能力较强，单次调用简单高效。通过 Skill schema 中的 field 定义构建 JSON schema 约束，减少幻觉。

### 5. 多轮对话: 状态机驱动

**选择**: `ConversationState` 状态机管理对话流程

```
START → SKILL_MATCHED → EXTRACTING → NEED_MORE_INFO ⟷ EXTRACTING → COMPLETE
```

**理由**: 状态清晰、易测试、易扩展。每轮对话只需传递当前 state + 已提取字段 + 缺失字段列表。

## Risks / Trade-offs

**[Skill 匹配准确率]** 当前基于关键词匹配，复合活动（如"充值送礼包"）可能匹配到多个 Skill
→ 缓解: 优先取第一个匹配，后续可引入 AI 分类

**[ChromaDB 内置 embedding 质量]** 默认 embedding 模型对中文的语义理解可能不够好
→ 缓解: 先测试效果，不行则换用 text-embedding-v3 (DashScope) 或 m3e-base

**[历史策划案格式不统一]** Confluence 导出的 Markdown 格式可能差异大
→ 缓解: 入库前做基本清洗（去掉图片链接、表格转文本），metadata 手动标注活动类型

**[LLM 提取准确率]** 复杂需求可能提取不准确或遗漏字段
→ 缓解: 策划确认环节兜底，所有输出需人工 review 后"盖章"

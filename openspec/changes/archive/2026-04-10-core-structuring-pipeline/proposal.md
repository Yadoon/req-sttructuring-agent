## Why

三国杀项目中，策划的运营活动需求以自然语言形式在 Confluence 上传达，开发和测试同学经常因为隐含假设（如"周五12点"未区分中午/凌晨、未说明限购次数）导致理解偏差，引发线上事故（如礼包超卖）。

需要一个 AI 辅助的结构化引擎，让策划用自然语言描述需求 → 系统自动识别活动类型、提取结构化字段、检索历史相似案例、反问缺失/歧义项 → 输出开发可直接使用的结构化需求卡片。

## What Changes

- 实现 **Skill 匹配引擎**：根据策划输入自动识别活动类型（礼包/充值/签到等），套用对应 schema
- 实现 **ChromaDB 向量检索**：将历史策划案向量化入库，检索 top-K 相似案例作为参考
- 实现 **AI 结构化提取**：构建 prompt 调用 LLM（Qwen/Claude），从自然语言中提取结构化字段
- 实现 **多轮对话补全**：对比 Skill schema 必填项，自动生成反问列表，引导策划补充缺失信息
- 提供 **CLI 交互入口**：策划输入自然语言 → 多轮对话 → 输出 YAML/JSON 需求卡片

## Capabilities

### New Capabilities
- `skill-matching`: 活动类型识别与 schema 匹配 — 根据自然语言输入匹配内置 Skill 定义，返回对应字段 schema
- `vector-retrieval`: 向量化检索历史策划案 — ChromaDB 存储 + 语义检索 + metadata 过滤，返回相似案例
- `ai-structuring`: AI 结构化提取与多轮补全 — LLM 驱动的字段提取 + 缺失项反问 + 需求卡片生成
- `cli-interaction`: CLI 交互入口 — 多轮对话驱动的需求结构化流程

### Modified Capabilities
（无已有 capability 需修改）

## Impact

- **新增代码**: `src/structuring/` 核心引擎、`src/retrieval/` 检索增强、`src/api/` CLI 入口
- **依赖**: chromadb（已安装）、openai SDK（已安装）、Qwen API
- **外部系统**: Confluence API（Phase 2，本次 MVP 用手动导入）
- **数据**: 需要 20-30 个历史策划案样本入库种子数据

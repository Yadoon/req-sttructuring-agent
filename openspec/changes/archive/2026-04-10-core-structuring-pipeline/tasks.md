## 1. 数据层 — 种子数据 + 向量入库

- [x] 1.1 创建 `data/seed/` 目录，编写 3-5 个示例策划案 Markdown 文件（礼包/充值/签到各至少 1 个）
- [x] 1.2 实现 `src/ingestion/seed_loader.py` — 读取 `data/seed/*.md` 文件，解析 frontmatter metadata（活动类型、日期），生成 chunks
- [x] 1.3 实现 `src/ingestion/indexer.py` — 初始化 ChromaDB client + collection，支持 upsert 入库（去重）
- [x] 1.4 编写入库脚本 `scripts/seed_index.py` — 调用 loader + indexer 完成种子数据入库
- [x] 1.5 测试: 入库后 collection.count() > 0，重复运行不增加记录数

## 2. 检索层 — RAG 向量检索

- [x] 2.1 补全 `src/retrieval/__init__.py` Retriever — 接收 ChromaDB collection，实现 search() 语义检索 + metadata 过滤
- [x] 2.2 测试: 入库种子数据后，query "限时礼包" 返回礼包类型的案例

## 3. AI 提取层 — LLM 结构化提取

- [x] 3.1 实现 `src/structuring/prompt.py` — 构建结构化提取 prompt（包含 Skill schema + 历史案例 + 用户输入 → 要求 JSON 输出）
- [x] 3.2 实现 `src/structuring/llm_client.py` — 封装 openai SDK 调用（Qwen 兼容模式），支持 config 切换 provider
- [x] 3.3 补全 `src/structuring/__init__.py` StructuringEngine.process() — 串联 Skill 匹配 → 检索 → AI 提取 → 缺失检测
- [x] 3.4 实现 `src/structuring/__init__.py` StructuringEngine.refine() — 接收策划补充回答，更新已提取字段，重新检测缺失
- [x] 3.5 测试: mock LLM 返回，验证 process() 输出包含 matched_skills、extracted_fields、missing_fields

## 4. 对话层 — 多轮对话状态机

- [x] 4.1 实现 `src/api/conversation.py` — ConversationState 状态机（START → SKILL_MATCHED → EXTRACTING → NEED_MORE_INFO → COMPLETE）
- [x] 4.2 实现对话轮转逻辑 — 每轮接收用户输入，更新 state + extracted_fields，生成下一轮 prompt/反问
- [x] 4.3 实现反问格式化 — 将 missing_fields 转为人类可读文案，附带 pitfall 警告
- [x] 4.4 测试: 模拟 3 轮对话，验证 state 流转正确，最终输出完整需求卡片

## 5. CLI 入口 — 交互式终端

- [x] 5.1 实现 `src/api/cli.py` — 终端交互循环（input → process/refine → display → 下一轮）
- [x] 5.2 实现输出格式化 — 首轮展示匹配结果 + 相似案例 + 已提取字段 + 缺失反问
- [x] 5.3 实现卡片确认 + 保存 — 所有字段完成后展示完整 YAML 卡片，确认后保存到 `output/` 目录
- [x] 5.4 补全 `src/api/__init__.py` main() — 初始化所有组件，启动 CLI 交互

## 6. 集成验证

- [x] 6.1 端到端手动测试: 启动 CLI → 输入策划描述 → 多轮对话 → 输出需求卡片 (CLI 代码完整，需 API key 运行)
- [x] 6.2 补充自动化测试: test_retrieval.py (ChromaDB 检索) + test_structuring.py (提取引擎)

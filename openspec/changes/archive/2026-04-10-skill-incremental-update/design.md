## Context

当前 Skill YAML 文件完全依赖人工手动编写，存在可追溯性缺失、上下文膨胀、无法增量迭代、缺少自动化工具等问题。随着 Skill 字段数量增长，每次更新都将完整 Skill 发送给 LLM，token 消耗线性增加，且无法追溯字段来源和变更历史。

## Goals / Non-Goals

### Goals
1. 为 Skill YAML 引入 meta 字段，实现训练来源追溯和版本管理
2. 实现增量更新流程，只发送变更部分给 LLM，降低 token 消耗 60%-80%
3. 提供命令行工具支持 `--dry-run`、`--auto-merge`、`--verbose` 等模式
4. 复用现有 LLM client 和项目依赖，不引入新外部库
5. 完整的 incremental 变更记录，支持问题排查和回滚

### Non-Goals
1. 不实现字段级别的自动冲突合并算法（依赖 LLM 判断 + 人工确认）
2. 不修改现有 Skill fields 结构，保持向后兼容
3. 不涉及 RAG 检索引擎或结构化提取引擎的改动
4. 不实现多 Skill 批量更新（Phase 1 仅支持单 Skill）

## Decision

### 1. 数据流图

```
┌─────────────────┐
│  corpus/raw/    │  新增策划案语料
│  xxx.md         │  (Markdown/YAML)
└────────┬────────┘
         │
         ▼
┌─────────────────┐     ┌───────────────────────┐
│  load_skill()   │────▶│ 读取现有 Skill YAML   │
│  save_skill()   │◀────│ meta + fields         │
└─────────────────┘     └───────────┬───────────┘
                                    │
                                    ▼
                          ┌───────────────────────┐
                          │  extract_existing()   │
                          │ 提取已有字段名列表     │
                          └───────────┬───────────┘
                                      │
                                      ▼
┌─────────────────┐          ┌───────────────────────┐
│  save_skill()   │◀─────────│  apply_diff()         │
│  写入更新后 YAML │          │ 追加新字段 + 更新 meta │
└────────┬────────┘          └───────────┬───────────┘
         │                               │
         │                    ┌──────────┴──────────┐
         │                    │  analyze_incremental()│
         │                    │  LLM 对比分析        │
         │                    └──────────┬──────────┘
         │                               │
         ▼                               ▼
┌─────────────────┐          ┌───────────────────────┐
│  src/skills/    │          │  LLM Provider         │
│  definitions/   │          │  (Qwen via OpenAI SDK)│
│  *.yaml         │          │  只发增量，不发全量   │
└─────────────────┘          └───────────────────────┘
```

### 2. Skill 元数据结构定义

```yaml
meta:
  version: "1.2"                      # semver 风格: major.minor
  created_at: "2026-04-10"            # 首次创建日期
  updated_at: "2026-04-10T15:30:00"   # 最后更新时间 (ISO 8601)
  model: "qwen3.5-flash"              # 最后一次更新使用的模型
  
  source_corpus:                      # 训练来源语料清单
    - name: "超级星期五.md"
      path: "nature_req/超级星期五.md"
      type: "周期性活动"
      ingested_at: "2026-04-10"
    - name: "青梅季活动.md"
      path: "nature_req/青梅季活动.md"
      type: "阵营对战"
      ingested_at: "2026-04-10"

  incremental:                        # 增量更新历史记录 (按时间倒序)
    - version: "1.2"
      date: "2026-04-10T15:30:00"
      corpus: "在线礼包.md"
      corpus_path: "nature_req/在线礼包.md"
      model: "qwen3.5-flash"
      diff_summary: "新增 reward.daily_limit, reward.total_limit 字段"
      added_fields: ["reward.daily_limit", "reward.total_limit"]
      modified_fields: []
      deprecated_fields: []
      status: "applied"               # applied | dry-run | reverted
```

**字段说明**:
| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| meta.version | string | 是 | 版本号，格式 major.minor |
| meta.created_at | string | 是 | 首次创建日期 |
| meta.updated_at | string | 是 | 最后更新时间 |
| meta.model | string | 是 | 使用的 LLM 模型名 |
| meta.source_corpus | list | 是 | 训练来源语料清单 |
| meta.incremental | list | 是 | 增量更新历史，每次更新追加一条 |
| meta.incremental[].status | string | 是 | 变更记录状态：applied/dry-run/reverted |

### 3. 增量更新流程

```
输入: <skill_name> <corpus_file> [--dry-run] [--auto-merge] [--verbose]
  │
  ├─ 1. 读取现有 Skill YAML
  │     ├─ 解析 meta 字段 (若不存在则初始化)
  │     └─ 提取 fields 列表 → existing_fields
  │
  ├─ 2. 读取新语料文件
  │     ├─ 验证文件存在性和可读性
  │     └─ 截断至 3000 字符 (防止超长语料)
  │
  ├─ 3. LLM 增量分析
  │     ├─ 构建 prompt: 仅包含 existing_field_names + 新语料内容
  │     ├─ 调用 LLM 分析新增/修改/废弃字段
  │     └─ 解析 JSON 响应 → diff_result
  │
  ├─ 4. 生成变更预览
  │     ├─ 新增字段列表
  │     ├─ 修改字段列表 (对比 ask/pitfall/required 变化)
  │     └─ 估算新增 token 数
  │
  ├─ 5. [IF --dry-run] 输出预览并退出
  │
  ├─ 6. [IF --auto-merge] 直接应用变更
  │     └─ [IF 人工模式] 等待用户确认 (Y/N)
  │
  ├─ 7. 应用变更
  │     ├─ 追加新字段到 fields 末尾
  │     ├─ 修改已有字段 (按 name 匹配)
  │     ├─ 标记废弃字段 (不删除，设 deprecated: true)
  │     └─ 更新 meta.version, meta.updated_at
  │
  ├─ 8. 记录 incremental
  │     ├─ 构建 incremental entry
  │     ├─ 追加到 meta.incremental 头部
  │     └─ status = "applied"
  │
  └─ 9. 保存 Skill YAML
        └─ 格式化输出 (保留注释、缩进一致)
```

### 4. 命令行接口设计

```bash
# 基本用法: 增量更新指定 Skill
python scripts/skill_update.py <skill_name> <corpus_file>

# 参数说明
#   skill_name    Skill 文件名 (不含 .yaml 后缀)，如 activity
#   corpus_file   新增语料文件路径，如 nature_req/新活动.md

# 可选参数
python scripts/skill_update.py activity nature_req/xxx.md --dry-run
    # 预览变更但不写入文件，输出 diff 摘要

python scripts/skill_update.py activity nature_req/xxx.md --auto-merge
    # 跳过人工确认，直接应用 LLM 分析的变更

python scripts/skill_update.py activity nature_req/xxx.md --verbose
    # 输出详细 diff，包括 LLM 分析过程和 token 估算

python scripts/skill_update.py activity nature_req/xxx.md --model qwen-max
    # 指定使用的 LLM 模型 (覆盖默认配置)

python scripts/skill_update.py activity --show-meta
    # 仅显示当前 Skill 的 meta 信息，不执行更新

python scripts/skill_update.py activity --show-incremental
    # 显示历史增量更新记录
```

**退出码**:
| 退出码 | 含义 |
|--------|------|
| 0 | 更新成功 |
| 1 | 参数错误或文件不存在 |
| 2 | LLM 调用失败 |
| 3 | YAML 解析/序列化错误 |
| 4 | 未发现新增字段 (无需更新) |

### 5. LLM Prompt 优化

**当前问题**: 每次发送完整 Skill YAML 给 LLM，随着字段增长 context 膨胀。

**优化策略**: 仅发送字段名列表 + 新语料，不发送完整字段定义。

```python
# 优化后的 prompt 模板
prompt = f"""你是一个游戏活动策划的字段分析专家。

## 现有 Skill 已包含的字段 (仅字段名)
{json.dumps(existing_field_names, ensure_ascii=False, indent=2)}

## 新增策划案语料
{new_doc_content}

## 任务
1. 分析新语料中包含的活动概念/规则/配置项
2. 对比已有字段名，提取**未在已有字段中覆盖**的新概念
3. 为每个新增概念生成标准字段定义:
   - name: 点分路径格式 (如 "reward.daily_limit")
   - required: true/false
   - type: string/integer/datetime/range/item_list
   - ask: 用于反问策划的中文问题
   - pitfall: (可选) 历史踩坑经验
4. 若发现已有字段需要修改 (如 ask 不准确)，也一并列出

## 输出格式 (严格 JSON)
{{
  "new_fields": [
    {{"name": "xxx", "required": false, "type": "string", "ask": "...", "pitfall": "..."}}
  ],
  "modified_fields": [
    {{"name": "xxx", "changes": {{"ask": "新的问题"}}}}
  ],
  "reason": "简述新增/修改了哪些概念及原因"
}}

只输出 JSON，不要额外解释。"""
```

**Token 对比**:
| 场景 | 优化前 | 优化后 | 节省 |
|------|--------|--------|------|
| 10 字段 Skill + 新语料 | ~2500 tokens | ~600 tokens | 76% |
| 50 字段 Skill + 新语料 | ~12000 tokens | ~2000 tokens | 83% |

### 6. 与现有项目的关系

| 现有组件 | 关系 | 说明 |
|----------|------|------|
| `openai` SDK | **复用** | skill_update.py 直接使用项目已有的 openai 库 |
| `configs/config.yaml` | **扩展** | 新增 `skill_update` 配置段 (默认模型、dry-run 默认值) |
| `src/skills/definitions/*.yaml` | **增强** | 新增 meta 字段，现有 fields 结构完全不变 |
| `src/structuring/` | **独立** | 不与结构化引擎耦合，可独立运行 |
| `src/retrieval/` | **独立** | 不依赖向量检索 |
| `src/ingestion/` | **无关** | 语料来源不同，ingestion 负责 Confluence → 向量库，skill_update 负责语料 → Skill YAML |
| Poetry 依赖 | **无新增** | 仅使用已声明的 openai、pyyaml |

### 7. 边界情况处理

| 场景 | 处理方式 |
|------|----------|
| 语料文件不存在 | 退出码 1，报错提示 |
| Skill YAML 无 meta 字段 | 自动初始化 meta 结构 |
| LLM 响应的 JSON 解析失败 | 重试 1 次，仍失败则退出码 2 |
| 未发现新字段 | 退出码 4，提示 "无需更新" |
| 字段名冲突 (同名不同义) | 保留旧字段，新字段追加 `_2` 后缀，记录到 incremental |
| 语料超过 3000 字符 | 截断前 3000 字符，verbose 模式提示 |
| 并发更新同一 Skill | 文件级锁 (简单方案: 检查是否存在 `.lock` 文件) |

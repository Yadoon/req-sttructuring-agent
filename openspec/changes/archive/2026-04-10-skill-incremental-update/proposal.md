## Problem

当前 Skill YAML 文件完全依赖人工手动编写，存在以下问题：

1. **缺乏可追溯性**：无法追溯每个字段定义来源于哪篇策划案、何时训练生成，后续维护困难
2. **上下文膨胀**：每次基于新策划案更新 Skill 时，都把完整 Skill 内容发送给 LLM，随着 Skill 内容增长，token 消耗线性增加
3. **无法增量迭代**：新增语料后只能覆盖重写，无法保留历史训练记录，出问题无法回滚
4. **缺少自动化流程**：没有命令行工具支持，策划或开发需手动修改 YAML 文件，效率低且易出错

## Proposed Solution

### 1. Skill YAML 增加 meta 字段

为每个 Skill YAML 文件新增 `meta` 字段，记录训练来源和版本信息：

```yaml
meta:
  generated_at: "2026-04-10T15:00:00+08:00"
  model: "qwen-max"
  sources:
    - corpus: "gift_pack_2026_spring.yaml"
      type: "历史策划案"
      date: "2026-03-15"
    - corpus: "gift_pack_2026_anniversary.yaml"
      type: "历史策划案"
      date: "2026-04-01"
  incremental:
    - version: 2
      date: "2026-04-10"
      corpus: "gift_pack_2026_anniversary.yaml"
      diff: "新增 content.限定标签 字段，新增 purchase.price 校验规则"
    - version: 1
      date: "2026-03-15"
      corpus: "gift_pack_2026_spring.yaml"
      diff: "初始化创建"
```

### 2. 增量更新脚本

实现 `scripts/skill_update.py`，核心流程：

```
输入: skill_name + new_corpus_file
 ↓
读取现有 Skill YAML，提取已有 fields
 ↓
对比新语料内容，计算差异（新增字段 / 修改字段 / 新增 pitfall）
 ↓
仅将差异部分 + 相关上下文发送给 LLM 生成更新建议
 ↓
人工确认或自动合并，更新 Skill YAML
 ↓
记录增量到 meta.incremental
```

关键设计：
- 使用 JSON Patch / diff 算法计算字段级差异
- 只发送变更部分给 LLM，token 消耗降低 60%-80%
- 每次更新自动追加 `meta.incremental` 记录

### 3. 命令行工具

```bash
# 增量更新指定 Skill
python scripts/skill_update.py gift_pack corpus/new_gift_pack_case.yaml

# 可选参数
python scripts/skill_update.py gift_pack corpus/new_case.yaml --dry-run    # 预览变更不写入
python scripts/skill_update.py gift_pack corpus/new_case.yaml --auto-merge # 自动合并无冲突变更
python scripts/skill_update.py gift_pack corpus/new_case.yaml --verbose    # 输出详细 diff
```

### 4. 目录结构调整

```
scripts/
  skill_update.py          # 增量更新主脚本
src/skills/
  definitions/             # 现有 Skill YAML（不变）
  meta/                    # 新增：可选分离的 meta 记录
corpus/                    # 新增：策划案语料存放
```

## Changes to Existing Artifacts

| Artifact | Change |
|----------|--------|
| `src/skills/definitions/*.yaml` | 新增 `meta` 字段（generated_at、sources、incremental），不影响现有 `fields` 结构 |
| `scripts/skill_update.py` | 新增文件，增量更新主脚本 |
| `configs/config.yaml` | 新增 skill_update 配置项（模型选择、是否 dry-run 默认值等） |
| `corpus/` | 新增目录，存放原始策划案语料文件 |
| `tests/test_skill_update.py` | 新增文件，增量更新脚本单元测试 |

## Acceptance Criteria

1. 所有现有 Skill YAML 可通过 `meta` 字段追溯训练来源
2. `skill_update.py` 支持增量模式，对比两次语料差异后只发送变更部分给 LLM
3. `meta.incremental` 完整记录每次版本变更的 diff 摘要
4. 命令行工具支持 `--dry-run` 预览模式
5. 单测覆盖率 ≥ 80%
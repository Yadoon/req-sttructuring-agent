# skill-meta Specification

## Purpose
TBD - created by archiving change skill-incremental-update. Update Purpose after archive.
## Requirements
### Requirement: Skill YAML meta 字段结构
系统 SHALL 在每个 Skill YAML 文件中包含 `meta` 字段，用于记录训练来源、版本信息和增量更新历史。

#### Scenario: meta 字段包含版本信息
- **WHEN** 查看任意 Skill YAML 文件
- **THEN** `meta` 字段 SHALL 包含 `version`（semver 格式 major.minor）、`created_at`（首次创建日期）、`updated_at`（最后更新时间，ISO 8601 格式）

#### Scenario: meta 字段包含模型信息
- **WHEN** 查看 Skill YAML 的 `meta` 字段
- **THEN** SHALL 包含 `model` 字段，记录最后生成/更新该 Skill 使用的 LLM 模型名称

#### Scenario: meta 字段包含训练来源清单
- **WHEN** 查看 Skill YAML 的 `meta.source_corpus` 字段
- **THEN** SHALL 包含语料清单列表，每条记录包含 `name`、`path`、`type`、`ingested_at` 四个字段，用于追溯每个字段的训练来源

#### Scenario: meta 字段包含增量更新历史
- **WHEN** 查看 Skill YAML 的 `meta.incremental` 字段
- **THEN** SHALL 包含按时间倒序排列的增量更新记录列表，每条记录包含 `version`、`date`、`corpus`、`corpus_path`、`model`、`diff_summary`、`added_fields`、`modified_fields`、`deprecated_fields`、`status` 字段

#### Scenario: 新建 Skill 时自动初始化 meta
- **WHEN** 首次创建 Skill YAML 文件
- **THEN** 系统 SHALL 自动初始化 `meta` 结构，`version` 设为 "1.0"，`created_at` 和 `updated_at` 设为当前时间，`source_corpus` 和 `incremental` 初始化为空列表

### Requirement: meta 字段向后兼容
系统 SHALL 确保 `meta` 字段的引入不影响现有 Skill `fields` 结构的解析和使用。

#### Scenario: 无 meta 字段的旧 Skill YAML
- **WHEN** 读取一个不包含 `meta` 字段的旧 Skill YAML 文件
- **THEN** `fields` 部分 SHALL 正常解析，系统提示 meta 字段缺失并建议重新生成

#### Scenario: 有 meta 字段的 Skill YAML
- **WHEN** 读取包含 `meta` 字段的 Skill YAML 文件
- **THEN** `meta` 和 `fields`  SHALL 分别独立解析，互不干扰

### Requirement: incremental 记录状态管理
系统 SHALL 通过 `meta.incremental[].status` 字段标识每条变更记录的状态。

#### Scenario: 已应用的变更
- **WHEN** 增量更新成功写入文件
- **THEN** 对应 incremental 记录的 `status` SHALL 为 "applied"

#### Scenario: 预览模式不写入
- **WHEN** 使用 `--dry-run` 模式执行增量更新
- **THEN** 生成的 incremental 记录 `status` SHALL 为 "dry-run"，不写入文件

#### Scenario: 回滚的变更
- **WHEN** 用户手动回滚某次增量更新
- **THEN** 对应 incremental 记录的 `status` SHALL 更新为 "reverted"


# incremental-update Specification

## Purpose
TBD - created by archiving change skill-incremental-update. Update Purpose after archive.
## Requirements
### Requirement: 增量更新脚本入口
系统 SHALL 提供 `scripts/skill_update.py` 脚本，支持通过命令行触发 Skill 增量更新流程。

#### Scenario: 基本增量更新
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> <corpus_file>`
- **THEN** 系统 SHALL 读取现有 Skill YAML 和新语料文件，计算差异后生成更新建议并写入文件

#### Scenario: 参数错误
- **WHEN** 提供的 skill_name 或 corpus_file 参数无效
- **THEN** 系统 SHALL 输出错误信息并以退出码 1 退出

#### Scenario: 语料文件不存在
- **WHEN** 指定的 corpus_file 路径不存在
- **THEN** 系统 SHALL 报错提示文件不存在并以退出码 1 退出

### Requirement: 增量语料分析
系统 SHALL 仅提取 Skill 已有字段名列表与新语料进行对比分析，不发送完整字段定义给 LLM。

#### Scenario: 构建增量 prompt
- **WHEN** 进行增量分析
- **THEN** prompt SHALL 仅包含现有字段名列表（JSON 数组格式）和截断后的新语料内容（最多 3000 字符）

#### Scenario: 语料超长截断
- **WHEN** 新语料文件内容超过 3000 字符
- **THEN** 系统 SHALL 截取前 3000 字符进行分析，在 verbose 模式下提示截断信息

#### Scenario: 未发现新字段
- **WHEN** LLM 分析结果显示无新增或修改字段
- **THEN** 系统 SHALL 提示"无需更新"并以退出码 4 退出

### Requirement: LLM 调用与 JSON 解析
系统 SHALL 调用 LLM 分析差异，解析返回的 JSON 结果为结构化变更数据。

#### Scenario: 正常 LLM 响应解析
- **WHEN** LLM 返回有效 JSON 响应
- **THEN** 系统 SHALL 解析出 `new_fields`（新增字段列表）、`modified_fields`（修改字段列表）和 `reason` 字段

#### Scenario: LLM JSON 解析失败重试
- **WHEN** LLM 响应的 JSON 解析失败
- **THEN** 系统 SHALL 重试 1 次，仍失败则以退出码 2 退出并报错

### Requirement: dry-run 预览模式
系统 SHALL 支持通过 `--dry-run` 参数预览变更但不写入文件。

#### Scenario: 执行 dry-run
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> <corpus_file> --dry-run`
- **THEN** 系统 SHALL 输出变更预览（新增字段、修改字段、token 估算），不修改任何文件

### Requirement: auto-merge 自动合并模式
系统 SHALL 支持通过 `--auto-merge` 参数跳过人工确认直接应用变更。

#### Scenario: 自动合并
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> <corpus_file> --auto-merge`
- **THEN** 系统 SHALL 直接应用 LLM 分析的变更，不等待用户确认

#### Scenario: 人工确认模式（默认）
- **WHEN** 执行不带 `--auto-merge` 的更新命令
- **THEN** 系统 SHALL 输出变更列表并等待用户确认（输入 Y/N）

### Requirement: verbose 详细输出模式
系统 SHALL 支持通过 `--verbose` 参数输出详细的分析过程和 token 估算信息。

#### Scenario: 开启 verbose 模式
- **WHEN** 执行更新命令时加上 `--verbose` 参数
- **THEN** 系统 SHALL 输出 LLM 分析过程、完整 diff、token 估算等详细信息

### Requirement: 应用变更到 Skill YAML
系统 SHALL 将 LLM 分析结果合并到现有 Skill YAML 文件中。

#### Scenario: 追加新字段
- **WHEN** 存在新增字段
- **THEN** 新字段 SHALL 追加到 `fields` 列表末尾

#### Scenario: 修改已有字段
- **WHEN** 存在需要修改的字段
- **THEN** 系统 SHALL 按 `name` 匹配已有字段并更新对应属性

#### Scenario: 废除字段处理
- **WHEN** 存在需要废除的字段
- **THEN** 系统 SHALL 不删除字段，而是设置 `deprecated: true` 标记

### Requirement: 版本自动递增
系统 SHALL 在每次成功更新后自动递增 `meta.version` 并更新 `meta.updated_at`。

#### Scenario: minor 版本号递增
- **WHEN** Skill YAML 当前 version 为 "1.0" 并成功应用增量更新
- **THEN** version SHALL 自动递增为 "1.1"

#### Scenario: 更新 updated_at 时间戳
- **WHEN** 成功应用增量更新
- **THEN** `meta.updated_at` SHALL 更新为当前时间的 ISO 8601 格式

### Requirement: 记录增量到 meta.incremental
系统 SHALL 在每次增量更新后生成 incremental 记录并追加到 `meta.incremental` 头部。

#### Scenario: 写入 incremental 记录
- **WHEN** 增量更新成功应用
- **THEN** 系统 SHALL 生成 incremental entry，包含当前版本、日期、语料信息、`diff_summary`、`added_fields`、`modified_fields`、`deprecated_fields` 和 `status: "applied"`，并追加到 `meta.incremental` 列表头部

### Requirement: 显示 meta 信息
系统 SHALL 支持通过 `--show-meta` 参数查看 Skill 的元数据信息。

#### Scenario: 查看 meta 信息
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> --show-meta`
- **THEN** 系统 SHALL 输出该 Skill 的完整 meta 信息，不执行更新操作

### Requirement: 显示历史增量记录
系统 SHALL 支持通过 `--show-incremental` 参数查看历史增量更新记录。

#### Scenario: 查看增量历史
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> --show-incremental`
- **THEN** 系统 SHALL 按时间倒序输出该 Skill 的所有 incremental 记录

### Requirement: 指定 LLM 模型
系统 SHALL 支持通过 `--model` 参数覆盖默认 LLM 模型配置。

#### Scenario: 指定自定义模型
- **WHEN** 执行 `python scripts/skill_update.py <skill_name> <corpus_file> --model qwen-max`
- **THEN** 系统 SHALL 使用指定的模型进行分析而非默认配置中的模型


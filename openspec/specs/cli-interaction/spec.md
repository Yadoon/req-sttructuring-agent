# cli-interaction Specification

## Purpose
TBD - created by archiving change core-structuring-pipeline. Update Purpose after archive.
## Requirements
### Requirement: CLI 多轮对话交互
系统 SHALL 提供 CLI 入口，策划通过终端输入自然语言，系统以多轮对话形式引导完成需求结构化。

#### Scenario: 正常对话流程
- **WHEN** 策划启动 CLI 并输入 "做一个周年庆礼包，充值满100送武将皮肤"
- **THEN** 系统显示: 识别到的活动类型、已提取的字段、缺失字段的反问列表、相似历史案例参考
- **THEN** 策划可逐一回答缺失字段的反问

#### Scenario: 对话补全字段
- **WHEN** 系统反问 "每人限购几次？" 且策划回答 "每人1次"
- **THEN** 系统 SHALL 将 purchase.limit_per_user 更新为 1，并继续检查剩余缺失字段

#### Scenario: 对话完成输出卡片
- **WHEN** 所有必填字段已补全
- **THEN** 系统显示完整的结构化需求卡片并询问策划确认
- **THEN** 确认后保存卡片到 `output/` 目录

### Requirement: 显示历史案例参考
系统 SHALL 在首轮回复中展示检索到的相似历史案例摘要，辅助策划参考。

#### Scenario: 展示相似案例
- **WHEN** 向量库中检索到相似案例
- **THEN** 系统显示案例标题、活动类型、关键字段值（如限购次数、时间范围）

#### Scenario: 无相似案例
- **WHEN** 向量库为空或无相似案例
- **THEN** 系统跳过案例展示，直接进入字段补全环节

### Requirement: 显示 pitfall 警告
系统 SHALL 在反问缺失字段时，如该字段在 Skill 定义中有 pitfall，MUST 同时展示 pitfall 警告。

#### Scenario: 限购字段 pitfall
- **WHEN** 系统反问 purchase.limit_per_user 字段
- **THEN** 同时显示警告: "历史事故: 未设限购导致礼包超卖"


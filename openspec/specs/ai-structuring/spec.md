# ai-structuring Specification

## Purpose
TBD - created by archiving change core-structuring-pipeline. Update Purpose after archive.
## Requirements
### Requirement: 从自然语言提取结构化字段
系统 SHALL 调用 LLM，根据 Skill schema 定义从策划的自然语言输入中提取结构化字段，输出 JSON 格式。

#### Scenario: 成功提取
- **WHEN** 策划输入 "周年庆礼包，售价30元宝，包含5000金币和100体力，4月10日中午12点开售，卖到月底"
- **THEN** 提取结果 SHALL 包含 activity.name、purchase.price、content.items、time.start、time.end 等字段的结构化值

#### Scenario: 部分信息不足
- **WHEN** 策划输入 "做一个限时礼包"
- **THEN** 提取结果仅包含可确定的字段（如 activity.name），其余字段为 null

### Requirement: 结合历史案例辅助提取
系统 SHALL 在构建 LLM prompt 时，将检索到的历史相似案例作为参考上下文，提升提取准确率和推荐合理默认值。

#### Scenario: 历史案例辅助推荐
- **WHEN** 检索到的历史案例中，所有同类礼包均设置了 limit_per_user=1
- **THEN** LLM 提取结果中 SHALL 推荐 purchase.limit_per_user 的参考值，并说明推荐依据

### Requirement: 生成缺失字段反问列表
系统 SHALL 对比提取结果与 Skill schema 必填字段，为每个缺失字段生成人类可读的反问文案。

#### Scenario: 生成反问
- **WHEN** 提取结果缺少 purchase.limit_per_user 字段
- **THEN** 系统生成反问文案，内容包含 Skill 定义的 ask 文本和 pitfall 警告（如有）

### Requirement: 输出结构化需求卡片
系统 SHALL 在所有必填字段补全后，输出完整的结构化需求卡片（JSON/YAML 格式）。

#### Scenario: 完整卡片输出
- **WHEN** 所有必填字段已提取或由策划补充完成
- **THEN** 系统输出包含所有字段的结构化卡片，格式为 YAML
- **THEN** 卡片包含 matched_skill、fields、similar_cases_summary 三部分


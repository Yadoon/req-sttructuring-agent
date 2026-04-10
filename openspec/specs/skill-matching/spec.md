# skill-matching Specification

## Purpose
TBD - created by archiving change core-structuring-pipeline. Update Purpose after archive.
## Requirements
### Requirement: 根据自然语言输入匹配活动类型
系统 SHALL 根据策划的自然语言输入，匹配内置的 Skill schema（礼包/充值/签到等），返回匹配结果列表。

#### Scenario: 单一活动类型匹配
- **WHEN** 策划输入 "做一个周年庆限时礼包"
- **THEN** 系统返回匹配结果包含 "礼包" Skill，且排在第一位

#### Scenario: 无匹配结果
- **WHEN** 策划输入 "今天天气真好"
- **THEN** 系统返回空匹配列表，提示用户描述更多细节

#### Scenario: 多类型复合匹配
- **WHEN** 策划输入 "充值满100送限时礼包"
- **THEN** 系统返回匹配结果包含 "充值活动" 和 "礼包" 两个 Skill

### Requirement: 返回 Skill 的必填字段列表
系统 SHALL 根据匹配到的 Skill，返回该活动类型的所有必填字段定义，包括字段名、类型、提问文案和历史 pitfall。

#### Scenario: 礼包 Skill 必填字段
- **WHEN** 匹配到 "礼包" Skill
- **THEN** 返回的必填字段 SHALL 包含 time.start、time.end、purchase.limit_per_user、purchase.price、content.items

### Requirement: 检测已提取字段的缺失项
系统 SHALL 对比 Skill schema 必填字段与已提取的字段，返回缺失字段列表。

#### Scenario: 部分字段已提取
- **WHEN** 已提取字段包含 activity.name 和 time.start
- **THEN** 缺失列表 SHALL 包含 time.end、purchase.limit_per_user 等未提供的必填字段

#### Scenario: 所有字段已提取
- **WHEN** 所有必填字段均已提取
- **THEN** 缺失列表为空


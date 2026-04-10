# vector-retrieval Specification

## Purpose
TBD - created by archiving change core-structuring-pipeline. Update Purpose after archive.
## Requirements
### Requirement: 向量化存储历史策划案
系统 SHALL 将历史策划案文档切分为 chunks 并存入 ChromaDB 向量库，每个 chunk 包含文本内容和 metadata（活动类型、日期等）。

#### Scenario: 入库种子数据
- **WHEN** 运行入库脚本，输入目录包含 Markdown 格式的策划案文件
- **THEN** 系统将每个文件作为一个 chunk 存入 ChromaDB，保留文件名作为 ID，活动类型作为 metadata

#### Scenario: 去重入库
- **WHEN** 同一个文件 ID 已存在于向量库中
- **THEN** 系统 SHALL 更新已有记录而非重复插入

### Requirement: 语义检索相似策划案
系统 SHALL 根据策划输入的自然语言描述，从向量库中检索 top-K 最相似的历史策划案。

#### Scenario: 成功检索
- **WHEN** 策划输入 "做一个限时礼包"
- **THEN** 系统返回最多 K 个相似历史策划案，每个包含文本内容、metadata 和相似度距离

#### Scenario: 按活动类型过滤
- **WHEN** 策划输入 "做一个限时礼包" 且已匹配到 "礼包" Skill
- **THEN** 检索结果 SHALL 优先返回活动类型为 "礼包" 的历史案例

#### Scenario: 无相似结果
- **WHEN** 向量库为空或无足够相似的结果
- **THEN** 系统返回空列表，流程继续不中断


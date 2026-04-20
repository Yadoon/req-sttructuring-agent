



# 需求结构化 Agent (RSA) 设计文档

## 1. 核心理念：一句话总结
将策划编写的自然语言需求，转化为**基于会话的、可多轮迭代、可追溯**的结构化工作流，最终输出高质量的自动化测试输入。

## 2. 核心价值 (Value Proposition)
*   **非一次性解析**：通过多轮对话（Session-based）弥补策划文档的逻辑断层。
*   **三层数据模型**：严格区分“事实源”、“业务逻辑”与“测试用例”。
*   **可追溯性 (Traceability)**：每一个测试点都能追溯到逻辑，每一个逻辑都能追溯到原文事实。

---

## 3. 流程图：需求转化工作流 (Workflow Diagram)

这个流程展示了从策划粘贴文档到最终产出结构化数据的全过程：

```mermaid
graph TD
    A[策划/用户] -->|1. 粘贴需求草案| B(静态前端 UI)
    B -->|2. 创建/同步会话| C[会话管理器 Session Manager]
    C -->|3. 载入历史上下文| D[结构化引擎 Structuring Engine]
    D -->|4. 调用 LLM 提取与规划| E{LLM 处理层}
    
    E -->|提取事实| F[SourceFact 事实源]
    E -->|推理规则| G[DerivedLogic 衍生逻辑]
    E -->|生成缺陷提问| H[QuestionPlan 问题计划]
    
    F & G & H -->|5. 返回结构化预览| B
    
    B -->|6. 针对问题补全信息| A
    A -->|7. 提供补充描述| B
    B -->|8. 迭代更新| D
    D -->|9. 最终产出| I[结构化需求文档 & 测试用例]
```

---

## 4. Agent 层级架构图 (Agent Hierarchy)

我们要集成的系统不是一个简单的 Prompt，而是一个具备“大脑”和“记忆”的分层体系：

```mermaid
graph BT
    subgraph "执行层 (Execution Layer)"
        L1[事实提取 Skill]
        L2[逻辑推理 Skill]
        L3[问题规划 Skill]
        L4[测试生成 Skill]
    end

    subgraph "大脑层 (Agent Core)"
        Core[结构化编排 Agent]
        Memory[(会话上下文 / 记忆模块)]
    end

    subgraph "接口层 (Interface Layer)"
        API[会话 API]
        UI[前端工作台]
    end

    L1 & L2 & L3 & L4 <--> Core
    Core <--> Memory
    Core <--> API
    API <--> UI
```

---

## 5. 数据模型定义 (Data Model)

为了保证“健壮性”，系统内部流转的数据必须遵循以下结构：

1.  **事实源 (SourceFact)**：
    *   保持原文证据。
    *   包含：版本号、配置文件名、UI 原始描述。
2.  **衍生逻辑 (DerivedLogic)**：
    *   从事实中推导出的业务规则（If-Then-Else）。
    *   包含：触发条件、前置约束、预期状态变更。
3.  **测试场景 (TestCase)**：
    *   基于逻辑的可执行步骤。
    *   包含：具体操作序列、断言检查点。
4.  **提问计划 (QuestionPlan)**：
    *   AI 发现的漏洞列表，用于引导用户补充。

---


## 5. Schema 分层设计

下面这部分是对外说明时建议直接引用的版本。它描述的是结构化需求文档的核心数据模型，以及 LLM 在多轮抽取中如何逐层收敛。

### 5.1 设计目标

Schema 分层的目标不是“把需求变成一个大 JSON”，而是将需求分析拆成可追踪、可校验、可迭代的几层：

- 原文里明确写出的内容，进入 `SourceFact`
- 由多个事实推导出的业务规则，进入 `DerivedLogic`
- 可以直接执行和验证的测试场景，进入 `TestCase`
- 多轮对话中尚未补齐的信息，进入 `QuestionPlan` 和 `MissingField`

这种设计的核心价值有三点：

- 事实和推断分离，降低幻觉和误判
- 规则和测试分离，便于审计和覆盖分析
- 追问过程和最终结果分离，便于多轮对话推进

### 5.2 总体结构

结构化结果的主干可以理解为：

```text
SourceFact -> DerivedLogic -> TestCase
               ^
               |
        QuestionPlan / MissingField
```

- `SourceFact` 是输入层，负责保留证据。
- `DerivedLogic` 是推理层，负责把事实组合成规则。
- `TestCase` 是输出层，负责生成测试用例。
- `QuestionPlan` 和 `MissingField` 是过程层，负责补齐缺失信息。

### 5.3 `SourceFact`

`SourceFact` 记录策划文档中明确出现、可以被直接验证的信息。

#### 字段

- `fact_id`
  - 事实编号，如 `F-001`
- `fact_type`
  - 事实类型，如：
    - `feature`
    - `rule`
    - `constraint`
    - `data`
    - `ui`
    - `api`
    - `version`
- `text`
  - 事实的自然语言描述
- `evidence`
  - 原文证据数组，每条证据包含：
    - `source_ref`
    - `quote`
    - `location`
- `confidence`
  - 事实置信度，通常较高

#### 例子

```json
{
  "fact_id": "F-001",
  "fact_type": "rule",
  "text": "活动时间为每月 1 日 00:00:00 到每月最后一天 23:59:59",
  "evidence": [
    {
      "source_ref": "section-2.1",
      "quote": "活动时间：每月 1 日 00:00:00 到每月最后一天 23:59:59",
      "location": "策划文档第 2 节"
    }
  ],
  "confidence": 0.98
}
```

### 5.4 `DerivedLogic`

`DerivedLogic` 用于表达从多个事实推导出来的业务规则、条件和异常。

#### 字段

- `logic_id`
  - 逻辑编号，如 `L-001`
- `logic_type`
  - 逻辑类型，如：
    - `condition`
    - `flow`
    - `mapping`
    - `validation`
    - `exception`
- `name`
  - 逻辑名称
- `source_fact_ids`
  - 该逻辑依赖哪些事实
- `preconditions`
  - 前置条件列表
- `rules`
  - 规则数组，通常表达 `when -> then`
- `state_changes`
  - 状态变化，适合描述“领取前/领取后”“未签到/已签到”
- `exceptions`
  - 异常和例外条件
- `confidence`
  - 逻辑置信度，通常低于事实层

#### 例子

```json
{
  "logic_id": "L-001",
  "logic_type": "condition",
  "name": "自然月签到发奖规则",
  "source_fact_ids": ["F-001", "F-002"],
  "preconditions": [
    "用户已登录",
    "活动处于开启状态"
  ],
  "rules": [
    {
      "when": "用户在活动页点击签到",
      "then": "发放当日奖励并记录连续签到天数"
    },
    {
      "when": "当天已领取过奖励",
      "then": "不可重复领取"
    }
  ],
  "exceptions": [
    "活动结束后不可继续签到",
    "服务器异常时允许重试一次"
  ],
  "confidence": 0.87
}
```

### 5.5 `TestCase`

`TestCase` 用于描述最终可以执行和验证的测试场景。

#### 字段

- `case_id`
  - 用例编号，如 `TC-001`
- `title`
  - 用例标题
- `test_level`
  - 测试层级：
    - `unit`
    - `api`
    - `ui`
    - `integration`
    - `e2e`
- `priority`
  - 优先级：
    - `P0`
    - `P1`
    - `P2`
- `type`
  - 用例类型：
    - `positive`
    - `negative`
    - `boundary`
    - `compatibility`
    - `regression`
- `linked_logic_ids`
  - 覆盖哪些逻辑
- `preconditions`
  - 前置条件
- `test_data`
  - 测试数据
- `steps`
  - 执行步骤
- `assertions`
  - 断言
- `postconditions`
  - 后置状态
- `tags`
  - 标签
- `confidence`
  - 用例置信度

#### 例子

```json
{
  "case_id": "TC-001",
  "title": "用户首次签到成功领取基础奖励",
  "test_level": "api",
  "priority": "P0",
  "type": "positive",
  "linked_logic_ids": ["L-001"],
  "preconditions": [
    "用户已登录",
    "活动处于开启状态"
  ],
  "steps": [
    {
      "step_id": "S-001",
      "action_type": "request",
      "action": "请求签到接口",
      "target": "/api/checkin",
      "expected": "返回成功"
    }
  ],
  "assertions": [
    {
      "assert_type": "api",
      "target": "response.code",
      "expected_value": "0"
    },
    {
      "assert_type": "state",
      "target": "user.checkin_days",
      "expected_value": "1"
    }
  ],
  "postconditions": [
    "奖励已发放",
    "连续签到天数增加 1"
  ],
  "confidence": 0.92
}
```

### 5.6 `QuestionPlan` 与 `MissingField`

这两层描述的是多轮对话中的过程信息，不属于最终测试结果本身。

#### `MissingField`

`MissingField` 用于表示当前还缺少什么信息。

- `path`
  - 缺失字段路径，例如 `metadata.requirement_id`
- `reason`
  - 为什么缺失
- `priority`
  - `high` / `medium` / `low`

#### `QuestionPlan`

`QuestionPlan` 用于描述下一轮应该问用户什么。

- `status`
  - 一般为 `need_more_info`
- `questions`
  - 问题列表，每项包含：
    - `field`
    - `question`
    - `reason`
    - `priority`
- `missing_fields`
  - 与问题对应的缺失字段列表

#### 例子

```json
{
  "status": "need_more_info",
  "missing_fields": [
    {
      "path": "derived_logic[0].rules[0].then",
      "reason": "缺少签到成功后的奖励发放结果",
      "priority": "high"
    }
  ],
  "questions": [
    {
      "field": "derived_logic[0].rules[0].then",
      "question": "用户签到成功后具体会发放什么奖励？",
      "reason": "用于生成断言和测试数据",
      "priority": "high"
    }
  ]
}
```

### 5.7 业务例子：每月签到礼包

以“每月签到礼包”为例，可以这样理解分层过程：

1. 策划文档先提供原始描述，例如：
   - 按自然月循环
   - 用户点击签到按钮领取奖励
   - 第 1 天、第 3 天、第 7 天有额外奖励
   - 同一天只能领取一次
   - 活动结束后不可继续签到
   - 服务器异常时允许重试一次

2. 系统将这些内容抽为 `SourceFact`，保留原文证据。

3. 再由多个事实归纳出 `DerivedLogic`，例如：
   - 只有活动开启时才能签到
   - 签到成功会增加连续签到天数
   - 同一天重复签到应被拦截
   - 接口失败时允许一次重试

4. 最后把这些逻辑落到 `TestCase`，形成：
   - 首次签到成功
   - 第 1 天、第 3 天、第 7 天奖励验证
   - 同一天重复签到失败
   - 接口异常后重试成功
   - 活动结束后不可签到

### 5.8 为什么要这样分层

LLM 在需求抽取里最常见的错误有两个：

- 把事实和推断混在一起
- 提前生成测试结论，导致无法追溯来源

三层分开以后，系统可以按顺序处理：

- 先抽事实，确认原文信息
- 再归纳规则，形成业务理解
- 最后生成测试用例，保证可执行

因此，最终可以把这套模型概括为：

- `SourceFact` 提供证据
- `DerivedLogic` 提供推理
- `TestCase` 提供落地
- `QuestionPlan` 提供补全路径

---

## 6. 术语对照与代码映射

为了让设计文档和代码保持一致，下面统一使用代码里的正式术语。后续如果读者要对照实现，可以直接按这一节映射。

### 6.1 最终文档对象

- `RequirementDocument`
  - 结构化需求的最终容器，对应 `src/structuring/schema.py` 中的 `RequirementDocument`
  - 它包含：
    - `schema_version`
    - `metadata`
    - `source_facts`
    - `derived_logic`
    - `test_cases`
    - `coverage`
    - `audit`

### 6.2 分层对象

- `SourceFact`
  - 原文事实层
  - 记录需求原文中明确出现的信息和证据
- `DerivedLogic`
  - 业务逻辑层
  - 由多个事实推导出的规则、流程、条件和异常
- `TestCase`
  - 测试用例层
  - 由逻辑层落地成可执行、可验证的测试场景

### 6.3 过程对象

- `MissingField`
  - 缺失字段对象
  - 用于表示当前还缺哪些信息
- `pending_items`
  - 缺口投影对象
  - 用于表示当前还缺哪些信息，以及它们的质量状态
- `PromptContext`
  - 提示词上下文对象
  - 用于把 skill、当前文档、历史对话、相似案例传给 LLM
- `ExtractionResult`
  - 结构化抽取结果
  - 包含最终 `document`，以及解析 trace、缺失字段、置信度等
- `ValidationResult`
  - 校验结果
  - 用于检查模型输出是否符合 schema

### 6.4 代码字段与设计文档字段对应

| 文档术语 | 代码字段 / 类名 | 说明 |
|---|---|---|
| 结构化需求文档 | `RequirementDocument` | 最终输出 |
| 原文事实 | `SourceFact` | 证据层 |
| 业务逻辑 | `DerivedLogic` | 推理层 |
| 测试用例 | `TestCase` | 执行层 |
| 缺失字段 | `MissingField` | 过程层 |
| 缺口投影 | `pending_items` | 过程层 |
| 提示词上下文 | `PromptContext` | 输入给 LLM 的上下文 |
| 抽取结果 | `ExtractionResult` | LLM 输出的结构化结果 |
| 校验结果 | `ValidationResult` | 校验输出 |

### 6.5 推荐阅读顺序

如果读者是第一次接触这套系统，建议按照以下顺序理解：

1. 先看 `RequirementDocument`
2. 再看 `SourceFact / DerivedLogic / TestCase`
3. 再看 `MissingField / pending_items`
4. 最后看 `PromptContext / ExtractionResult / ValidationResult`

这样可以先建立“最终长什么样”的直觉，再理解“系统如何一步步把需求抽出来”。

---

## 7. 结语 (Closing Line)

> **“不是在做一个简单的转换器，而是在打造一个能够辅助思考、自动排雷的需求分析专家。”**

---

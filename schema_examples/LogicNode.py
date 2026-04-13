from pydantic import BaseModel, Field
from typing import List, Optional


class LogicNode(BaseModel):
    node_id: str = Field(description="全局唯一ID，例如 LN_001")
    intent: str = Field(description="该逻辑点的核心意图，如 '校验限免资格'")
    source_ref: str = Field(description="对应原文的哪一章哪一节，确保可追溯")

    # 核心逻辑三要素
    trigger: str = Field(description="触发操作，如 '点击将池按钮'")
    conditions: List[str] = Field(description="前提条件列表，如 ['等级>=10', '未领取']")
    expected_outcome: str = Field(description="系统应有的反馈，如 '弹出领取成功弹窗'")

    # 状态变更
    state_changes: Optional[List[str]] = Field(description="导致的全局状态变更，如 ['reward_status = collected']")
    version_tag: str = Field(description="关联的Jira版本号，如 '4.5.5'")


class StructuredRequirement(BaseModel):
    feature_name: str
    nodes: List[LogicNode]
    gaps: List[str] = Field(description="AI审计出的逻辑漏洞或矛盾点")


# 2. 定义 Skill 执行器
class AI_Skill_Executor:
    def __init__(self, skill_config):
        self.prompt = skill_config['prompt']
        self.schema = skill_config['schema']

    def run(self, input_data):
        # 这里调用你的 LLM API (如 OpenAI, Claude 等)
        # 强制要求返回 JSON
        response = llm.call(system=self.prompt, user=input_data, response_format="json")
        # 使用 Pydantic 进行健壮性校验
        return self.schema.parse_raw(response)

# 3. 集成到系统的主逻辑
def requirement_parsing_pipeline(jira_text):
    # 初始化三个 Agent
    extractor = AI_Skill_Executor(SKILL_A_CONFIG)
    architect = AI_Skill_Executor(SKILL_B_CONFIG)
    auditor = AI_Skill_Executor(SKILL_C_CONFIG)

    # 逻辑流转
    facts = extractor.run(jira_text)
    logic_model = architect.run({"facts": facts, "raw_text": jira_text})
    audit_report = auditor.run({"model": logic_model, "raw_text": jira_text})

    return {
        "structured_data": logic_model,
        "audit_suggestions": audit_report
    }
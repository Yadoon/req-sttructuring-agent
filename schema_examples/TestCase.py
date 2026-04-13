class TestCase(BaseModel):
    case_id: str
    title: str = Field(description="清晰的用例标题")
    priority: str = Field(regex="^(P0|P1|P2)$")

    # 环境与前置
    pre_conditions: List[str] = Field(description="执行该用例前，设备应处于的状态")

    # 抽象步骤
    steps: List[dict] = Field(description="抽象步骤序列，例如 [{'action': 'CLICK', 'target': '领红包'}]")

    expected: str = Field(description="最终检查点")
    linked_logic_node: str = Field(description="关联的逻辑节点ID，用于RTM溯源")
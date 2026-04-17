"""多轮对话状态机 — 管理策划需求采集的对话流程"""

from enum import Enum

from loguru import logger


class ConversationState(Enum):
    """对话状态"""
    START = "start"
    SKILL_MATCHED = "skill_matched"
    EXTRACTING = "extracting"
    NEED_MORE_INFO = "need_more_info"
    COMPLETE = "complete"


class Conversation:
    """
    多轮对话管理器。

    流程: START → SKILL_MATCHED → EXTRACTING → NEED_MORE_INFO ⟷ EXTRACTING → COMPLETE
    """

    def __init__(self, engine, max_rounds: int = 5):
        self._engine = engine
        self._max_rounds = max_rounds
        self._state = ConversationState.START
        self._skill_name: str | None = None
        self._extracted: dict = {}
        self._missing: list[dict] = []
        self._similar_cases: list[dict] = []
        self._round = 0
        self._history: list[dict] = []

    @property
    def state(self) -> ConversationState:
        return self._state

    @property
    def round(self) -> int:
        return self._round

    @property
    def extracted_fields(self) -> dict:
        return self._extracted

    @property
    def missing_fields(self) -> list[dict]:
        return self._missing

    @property
    def similar_cases(self) -> list[dict]:
        return self._similar_cases

    def handle_input(self, user_input: str) -> dict:
        """
        处理用户输入，返回本轮结果。

        Returns:
            {
                "state": ConversationState,
                "message": str,           # 给用户的提示/反问
                "extracted_fields": dict,
                "missing_fields": list,
                "similar_cases": list,
                "structured_card": dict | None,
            }
        """
        self._round += 1
        self._history.append({"role": "user", "content": user_input})
        logger.info(f"第 {self._round} 轮对话, 当前状态: {self._state.value}")

        if self._state in (ConversationState.START, ConversationState.SKILL_MATCHED):
            return self._handle_first_input(user_input)
        elif self._state in (ConversationState.EXTRACTING, ConversationState.NEED_MORE_INFO):
            return self._handle_refine(user_input)
        else:
            return self._build_response("对话已完成", ConversationState.COMPLETE)

    def _handle_first_input(self, user_input: str) -> dict:
        """首轮输入: 匹配 skill + 提取字段"""
        # Legacy conversation flow keeps the old engine envelope for compatibility.
        result = self._engine.process(user_input)

        if result["status"] == "no_skill_matched":
            self._state = ConversationState.START
            return self._build_response(
                result.get("message", "未识别到活动类型，请描述更多细节"),
                ConversationState.START,
            )

        self._skill_name = result["matched_skills"][0]
        self._extracted = result["extracted_fields"]
        self._missing = result["missing_fields"]
        self._similar_cases = result.get("similar_cases", [])

        if result["status"] == "complete":
            self._state = ConversationState.COMPLETE
            return self._build_response(
                "所有必填字段已提取完成！",
                ConversationState.COMPLETE,
                structured_card=result["structured_card"],
            )

        self._state = ConversationState.NEED_MORE_INFO
        message = format_followup_questions(self._missing)
        return self._build_response(message, ConversationState.NEED_MORE_INFO)

    def _handle_refine(self, user_input: str) -> dict:
        """后续轮: 补充信息"""
        if self._round > self._max_rounds:
            self._state = ConversationState.COMPLETE
            return self._build_response(
                f"已达到最大对话轮数 ({self._max_rounds})，以当前信息生成需求卡片。",
                ConversationState.COMPLETE,
                structured_card=self._extracted,
            )

        self._state = ConversationState.EXTRACTING
        result = self._engine.refine(user_input, self._skill_name, self._extracted)

        self._extracted = result["extracted_fields"]
        self._missing = result["missing_fields"]

        if result["status"] == "complete":
            self._state = ConversationState.COMPLETE
            return self._build_response(
                "所有必填字段已提取完成！",
                ConversationState.COMPLETE,
                structured_card=result["structured_card"],
            )

        self._state = ConversationState.NEED_MORE_INFO
        message = format_followup_questions(self._missing)
        return self._build_response(message, ConversationState.NEED_MORE_INFO)

    def _build_response(
        self,
        message: str,
        state: ConversationState,
        structured_card: dict | None = None,
    ) -> dict:
        self._history.append({"role": "assistant", "content": message})
        return {
            "state": state,
            "message": message,
            "extracted_fields": self._extracted,
            "missing_fields": self._missing,
            "similar_cases": self._similar_cases,
            "structured_card": structured_card,
        }


def format_followup_questions(missing_fields: list[dict]) -> str:
    """
    将缺失字段列表转为人类可读的反问文案。
    """
    if not missing_fields:
        return "所有信息已收集完毕。"

    lines = ["还需要以下信息：\n"]
    for i, field in enumerate(missing_fields, 1):
        path = field.get("path") or field.get("field") or field.get("name") or f"unknown_{i}"
        reason = (
            field.get("reason")
            or field.get("suggested_question")
            or field.get("ask")
            or field.get("pitfall")
            or "Missing required field"
        )
        lines.append(f"  {i}. {path} - {reason}")
    lines.append("\n请补充上述信息（可以一次回答多项）。")
    return "\n".join(lines)

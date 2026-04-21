"""Multi-round conversation state machine for collecting planning requirements."""

from enum import Enum

from loguru import logger


class ConversationState(Enum):
    """Conversation state."""

    START = "start"
    SKILL_MATCHED = "skill_matched"
    EXTRACTING = "extracting"
    NEED_MORE_INFO = "need_more_info"
    COMPLETE = "complete"


class Conversation:
    """
    Multi-round conversation manager.

    Flow: START -> SKILL_MATCHED -> EXTRACTING -> NEED_MORE_INFO <-> EXTRACTING -> COMPLETE
    """

    def __init__(self, engine, max_rounds: int = 100):
        self._engine = engine
        self._max_rounds = max_rounds
        self._state = ConversationState.START
        self._skill_name: str | None = None
        self._extracted: dict = {}
        self._pending_items: list[dict] = []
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
    def pending_items(self) -> list[dict]:
        return self._pending_items

    @property
    def similar_cases(self) -> list[dict]:
        return self._similar_cases

    def handle_input(self, user_input: str) -> dict:
        """
        Process user input and return the current round result.

        Returns:
            {
                "state": ConversationState,
                "message": str,  # User-facing prompt or follow-up question
                "extracted_fields": dict,
                "pending_items": list,
                "similar_cases": list,
                "structured_card": dict | None,
            }
        """
        self._round += 1
        self._history.append({"role": "user", "content": user_input})
        logger.info(f"Conversation round {self._round}, current state: {self._state.value}")

        if self._state in (ConversationState.START, ConversationState.SKILL_MATCHED):
            return self._handle_first_input(user_input)
        if self._state in (ConversationState.EXTRACTING, ConversationState.NEED_MORE_INFO):
            return self._handle_refine(user_input)
        return self._build_response("Conversation already completed.", ConversationState.COMPLETE)

    def _handle_first_input(self, user_input: str) -> dict:
        """First input: match skill and extract pending items."""
        # Legacy conversation flow keeps the old engine envelope for compatibility.
        result = self._engine.process(user_input)

        if result["status"] == "no_skill_matched":
            self._state = ConversationState.START
            return self._build_response(
                result.get("message", "No matching activity type was detected. Please provide more details."),
                ConversationState.START,
            )

        self._skill_name = result["matched_skills"][0]
        self._extracted = result["extracted_fields"]
        self._pending_items = result.get("pending_items", [])
        self._similar_cases = result.get("similar_cases", [])

        if result["status"] == "complete":
            self._state = ConversationState.COMPLETE
            return self._build_response(
                "All required fields have been extracted.",
                ConversationState.COMPLETE,
                structured_card=result["structured_card"],
            )

        self._state = ConversationState.NEED_MORE_INFO
        message = format_pending_items_message(self._pending_items)
        return self._build_response(message, ConversationState.NEED_MORE_INFO)

    def _handle_refine(self, user_input: str) -> dict:
        """Later rounds: provide additional information."""
        if self._round > self._max_rounds:
            self._state = ConversationState.COMPLETE
            return self._build_response(
                f"Maximum conversation rounds reached ({self._max_rounds}). Generating the requirement card from current information.",
                ConversationState.COMPLETE,
                structured_card=self._extracted,
            )

        self._state = ConversationState.EXTRACTING
        result = self._engine.refine(user_input, self._skill_name, self._extracted)

        self._extracted = result["extracted_fields"]
        self._pending_items = result.get("pending_items", [])

        if result["status"] == "complete":
            self._state = ConversationState.COMPLETE
            return self._build_response(
                "All required fields have been extracted.",
                ConversationState.COMPLETE,
                structured_card=result["structured_card"],
            )

        self._state = ConversationState.NEED_MORE_INFO
        message = format_pending_items_message(self._pending_items)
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
            "pending_items": self._pending_items,
            "similar_cases": self._similar_cases,
            "structured_card": structured_card,
        }


def format_pending_items_message(pending_items: list[dict]) -> str:
    """Convert pending items into a human-readable follow-up message."""
    if not pending_items:
        return "All information has been collected. 完毕"

    lines = ["The following pending items still need to be resolved:\n"]
    for i, field in enumerate(pending_items, 1):
        path = field.get("path") or field.get("field") or field.get("name") or f"unknown_{i}"
        reason = (
            field.get("reason")
            or field.get("suggested_question")
            or field.get("ask")
            or field.get("pitfall")
            or "Missing required field"
        )
        lines.append(f"  {i}. {path} - {reason}")
    lines.append("\nPlease provide the missing information above. You may answer multiple items at once.")
    return "\n".join(lines)

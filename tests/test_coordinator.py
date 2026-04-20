import pytest

from api.coordinator import ConversationCoordinator, format_validation_error_details
from api.errors import ConfirmationConflictError
from structuring.protocol import ExtractionResult, PendingItemStatus
from structuring.schema import RequirementDraft


def _extraction_payload(status="need_more_info"):
    return ExtractionResult.model_validate(
        {
            "status": status,
            "document": {
                "schema_version": "draft",
            },
            "pending_items": [{"path": "time.end", "reason": "Missing required field"}],
            "confidence": 0.9,
            "notes": [],
        }
    )


class _SkillManager:
    def get_pending_items(self, skill_name, extracted):
        required = []
        activity = extracted.get("activity") or {}
        time = extracted.get("time") or {}
        if not activity.get("name"):
            required.append({"path": "activity.name", "reason": "Need activity name"})
        if not time.get("end"):
            required.append({"path": "time.end", "reason": "Need end time"})
        return required


def test_coordinator_tracks_conversation_state():
    coordinator = ConversationCoordinator(_SkillManager())
    coordinator.record_user_input("五一礼包")
    extraction = _extraction_payload()
    coordinator.update_extraction("gift_pack", extraction.document, extraction)

    assert coordinator.context.round == 1
    assert coordinator.context.skill_name == "gift_pack"
    assert coordinator.context.stage == "need_more_info"
    assert [item.path for item in coordinator.context.pending_items] == ["activity.name", "time.end"]


def test_coordinator_tracks_pending_items_only():
    coordinator = ConversationCoordinator()
    coordinator.context.pending_items = [{"path": "time.end", "reason": "Missing required field"}]

    assert len(coordinator.context.pending_items) == 1
    assert coordinator.context.pending_items[0]["path"] == "time.end"


def test_coordinator_derives_pending_items_from_current_document():
    coordinator = ConversationCoordinator(_SkillManager())
    document = RequirementDraft.model_validate({"schema_version": "draft", "activity": {"name": "monthly gift pack"}})
    extraction = _extraction_payload()

    coordinator.update_extraction("gift_pack", document, extraction)

    assert [item.path for item in coordinator.context.pending_items] == ["time.end"]


def test_coordinator_overlay_keeps_conflicting_quality():
    coordinator = ConversationCoordinator(_SkillManager())
    document = RequirementDraft.model_validate({"schema_version": "draft", "activity": {"name": "monthly gift pack"}})
    extraction = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": document.model_dump(),
            "pending_items": [
                {
                    "path": "time.end",
                    "reason": "Incoming time conflicts with prior value",
                    "quality": "conflicting",
                    "priority": "high",
                    "current": "monthly gift pack",
                    "incoming": "tomorrow",
                }
            ],
            "confidence": 0.9,
            "notes": [],
        }
    )

    coordinator.update_extraction("gift_pack", document, extraction)

    assert coordinator.context.pending_items[0].path == "time.end"
    assert coordinator.context.pending_items[0].quality.value == "conflicting"
    assert coordinator.context.pending_items[0].details[0]["current"] == "monthly gift pack"
    assert coordinator.context.pending_items[0].details[0]["incoming"] == "tomorrow"


def test_coordinator_marks_ambiguous_details_explicitly():
    coordinator = ConversationCoordinator(_SkillManager())
    document = RequirementDraft.model_validate({"schema_version": "draft", "activity": {"name": "monthly gift pack"}})
    extraction = ExtractionResult.model_validate(
        {
            "status": "need_more_info",
            "document": document.model_dump(),
            "pending_items": [
                {
                    "path": "time.end",
                    "reason": "Could refer to calendar day or business day",
                    "quality": "ambiguous",
                    "priority": "high",
                    "details": ["Could refer to calendar day or business day"],
                }
            ],
            "confidence": 0.9,
            "notes": [],
        }
    )

    coordinator.update_extraction("gift_pack", document, extraction)

    assert coordinator.context.pending_items[0].quality.value == "ambiguous"
    assert coordinator.context.pending_items[0].details == ["Could refer to calendar day or business day"]


def test_coordinator_sets_stage_and_archive():
    coordinator = ConversationCoordinator()
    coordinator.set_stage("need_more_info")
    coordinator.archive()

    assert coordinator.context.stage == "archived"
    assert coordinator.context.archive_state == "archived"


def test_coordinator_maps_extraction_status_to_stage():
    coordinator = ConversationCoordinator()
    invalid = _extraction_payload(status="invalid")
    complete = _extraction_payload(status="complete")

    assert coordinator.next_state_for_extraction(invalid) == "invalid"
    assert coordinator.next_state_for_extraction(complete) == "complete"
    assert coordinator.next_state_for_extraction(_extraction_payload()) == "need_more_info"


def test_coordinator_advances_stage_for_extraction():
    coordinator = ConversationCoordinator()
    extraction = _extraction_payload(status="complete")
    stage = coordinator.advance_for_extraction(extraction)

    assert stage == "complete"
    assert coordinator.context.stage == "complete"


def test_coordinator_context_starts_at_start():
    coordinator = ConversationCoordinator()
    assert coordinator.context.stage == "start"


def test_coordinator_maps_stage_to_phase():
    coordinator = ConversationCoordinator()
    assert coordinator.conversation_phase() == "initial"
    coordinator.set_stage("need_more_info")
    assert coordinator.conversation_phase() == "refine"
    coordinator.set_stage("complete")
    assert coordinator.conversation_phase() == "done"


def test_coordinator_turn_action_matches_phase():
    coordinator = ConversationCoordinator()
    assert coordinator.turn_action() == "handle_first_input"
    coordinator.set_stage("need_more_info")
    assert coordinator.turn_action() == "handle_refine"
    coordinator.set_stage("complete")
    assert coordinator.turn_action() == "done"


def test_coordinator_builds_turn_context():
    coordinator = ConversationCoordinator()
    coordinator.context.skill_name = "gift_pack"
    coordinator.context.document = _extraction_payload().document
    coordinator.context.pending_items = [{"path": "time.end", "reason": "Missing required field"}]

    ctx = coordinator.build_turn_context("five one gift pack")

    assert ctx.skill_name == "gift_pack"
    assert ctx.current_document is not None
    assert ctx.pending_items[0].path == "time.end"


def test_coordinator_builds_question_context():
    coordinator = ConversationCoordinator()
    coordinator.context.skill_name = "gift_pack"
    coordinator.context.document = _extraction_payload().document
    coordinator.context.pending_items = [{"path": "time.end", "reason": "Missing required field"}]
    coordinator.context.similar_cases = [{"text": "example"}]

    ctx = coordinator.build_question_context("five one gift pack")

    assert ctx.skill_name == "gift_pack"
    assert ctx.pending_items[0].path == "time.end"
    assert ctx.conversation_history[0].content == "five one gift pack"


def test_validation_error_paths_are_canonicalized():
    coordinator = ConversationCoordinator()
    details = format_validation_error_details(
        [
            {"loc": ("SourceFacts", 0, "id"), "msg": "Field required"},
            {"loc": ("DerivedLogic", 0, "description"), "msg": "Field required"},
            {"loc": ("TestCases", 0, "group"), "msg": "Field required"},
        ],
        coordinator._canonicalize_pending_path,
    )

    assert [item["path"] for item in details] == [
        "source_facts[0].fact_id",
        "derived_logic[0].name",
        "test_cases[0].tags",
    ]


def test_confirm_test_persists_blocked_pending_items_on_failure():
    coordinator = ConversationCoordinator()
    coordinator.context.document = RequirementDraft.model_validate(
        {
            "schema_version": "1.0",
            "metadata": {
                "project_id": "demo",
                "requirement_id": "REQ-001",
                "source_type": "manual",
                "source_uri": "",
                "language": "zh-CN",
                "generated_at": "2026-04-13T00:00:00+08:00",
            },
            "source_facts": [],
            "derived_logic": [],
            "test_cases": [
                {
                    "case_id": "TC-001",
                    "title": "签到成功",
                }
            ],
        }
    )

    with pytest.raises(ConfirmationConflictError):
        coordinator.confirm_test()

    assert coordinator.context.pending_items
    assert coordinator.context.pending_items[0].status == PendingItemStatus.blocked
    assert coordinator.context.pending_items[0].path == "test_cases[0].test_level"


def test_confirm_requirement_accepts_requirement_draft_without_final_test_case_fields():
    coordinator = ConversationCoordinator()
    coordinator.context.document = RequirementDraft.model_validate(
        {
            "schema_version": "draft",
            "activity": {"name": "每月签到礼包"},
            "time": {"start": "每月1日 00:00:00", "end": "每月最后一天 23:59:59"},
            "test_cases": [
                {
                    "title": "重复签到",
                    "expected": "仅一次签到成功",
                    "tags": ["重复签到"],
                }
            ],
        }
    )

    coordinator.confirm_requirement()

    assert coordinator.context.stage == "confirm_requirement"
    assert isinstance(coordinator.context.document, RequirementDraft)

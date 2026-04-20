from src.api.server import SuccessResponse


def test_legacy_success_response_has_explicit_flag():
    payload = {
        "legacy": True,
        "status": "need_more_info",
        "message": "please provide more info",
        "matched_skills": ["signup"],
        "extracted_fields": {},
        "pending_items": [],
        "similar_cases": [],
    }

    resp = SuccessResponse.model_validate(payload)

    assert resp.legacy is True
    assert resp.status == "need_more_info"

from src.api.server import SuccessResponse


def test_legacy_success_response_has_explicit_flag():
    payload = {
        "legacy": True,
        "status": "need_more_info",
        "message": "请补充更多信息",
        "matched_skills": ["签到"],
        "extracted_fields": {},
        "missing_fields": [],
        "similar_cases": [],
    }

    resp = SuccessResponse.model_validate(payload)

    assert resp.legacy is True
    assert resp.status == "need_more_info"

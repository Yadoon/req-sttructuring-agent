from structuring.llm_client import LLMClient


def test_parse_json_payload_accepts_plain_json():
    payload = LLMClient._parse_json_payload('{"status":"need_more_info","missing_fields":[]}')
    assert payload["status"] == "need_more_info"


def test_parse_json_payload_accepts_json_code_block():
    payload = LLMClient._parse_json_payload("```json\n{\"status\":\"complete\"}\n```")
    assert payload["status"] == "complete"


def test_parse_json_payload_extracts_embedded_json():
    payload = LLMClient._parse_json_payload("Here is the result:\n{\"status\":\"complete\",\"notes\":[]}\nThanks.")
    assert payload["status"] == "complete"

import json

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


def test_extract_json_with_trace_reports_parse_error(monkeypatch):
    client = object.__new__(LLMClient)
    client.chat = lambda *args, **kwargs: "plain text without json"

    trace = client.extract_json_with_trace([{"role": "user", "content": "hello"}])

    assert trace.parsed == {}
    assert trace.raw_response == "plain text without json"
    assert trace.parse_error is not None


def test_log_parse_failure_keeps_raw_response_in_trace_log(monkeypatch):
    client = object.__new__(LLMClient)
    client._model = "demo-model"

    captured = {}

    def fake_error(message):
      captured["message"] = message

    monkeypatch.setattr("structuring.llm_client.llm_logger.error", fake_error)
    monkeypatch.setattr("structuring.llm_client.logger.warning", lambda *args, **kwargs: None)

    client._log_parse_failure([{"role": "user", "content": "hello"}], "raw payload here", json.JSONDecodeError("bad", "", 0))

    assert "raw payload here" in captured["message"]

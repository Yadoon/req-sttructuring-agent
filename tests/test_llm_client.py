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


def test_chat_uses_response_format_for_structured_outputs(monkeypatch):
    client = object.__new__(LLMClient)
    client._model = "demo-model"
    client._supports_structured_outputs = True
    client._structured_output_mode = "json_object"

    captured = {}

    class DummyUsage:
        prompt_tokens = 1
        completion_tokens = 2

    class DummyResp:
        usage = DummyUsage()
        choices = [type("Choice", (), {"message": type("Msg", (), {"content": '{"ok": true}'})()})()]

    def fake_create(**kwargs):
        captured.update(kwargs)
        return DummyResp()

    client._client = type("DummyClient", (), {"chat": type("Chat", (), {"completions": type("Completions", (), {"create": staticmethod(fake_create)})()})()})()

    result = client.chat([{"role": "user", "content": "hello"}], temperature=0.2)

    assert captured["response_format"] == {"type": "json_object"}
    assert result == '{"ok": true}'


def test_chat_falls_back_without_response_format_on_provider_error(monkeypatch):
    client = object.__new__(LLMClient)
    client._model = "demo-model"
    client._supports_structured_outputs = True
    client._structured_output_mode = "json_object"

    calls = []

    class DummyUsage:
        prompt_tokens = 1
        completion_tokens = 2

    class DummyResp:
        usage = DummyUsage()
        choices = [type("Choice", (), {"message": type("Msg", (), {"content": '{"ok": true}'})()})()]

    def fake_create(**kwargs):
        calls.append(kwargs)
        if "response_format" in kwargs:
            raise ValueError("unsupported parameter: response_format")
        return DummyResp()

    client._client = type("DummyClient", (), {"chat": type("Chat", (), {"completions": type("Completions", (), {"create": staticmethod(fake_create)})()})()})()

    result = client.chat([{"role": "user", "content": "hello"}], temperature=0.2)

    assert len(calls) == 2
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]
    assert result == '{"ok": true}'


def test_claude_provider_alias_maps_to_anthropic(monkeypatch):
    captured = {}

    class DummyOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.chat = type(
                "Chat",
                (),
                {"completions": type("Completions", (), {"create": staticmethod(lambda **kwargs: None)})()},
            )()

    monkeypatch.setattr("structuring.llm_client.OpenAI", DummyOpenAI)

    client = LLMClient(
        {
            "provider": "claude",
            "providers": {
                "anthropic": {
                    "api_key": "test-key",
                    "model": "claude-sonnet-4-6@default",
                    "base_url": "https://example.invalid/v1",
                }
            },
        }
    )

    assert client._provider == "anthropic"
    assert client._supports_structured_outputs is True
    assert captured["base_url"] == "https://example.invalid/v1"

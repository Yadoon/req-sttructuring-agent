"""LLM client and JSON parsing helpers."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from loguru import logger as app_logger, logger
from openai import OpenAI

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

llm_logger = app_logger.bind(name="llm_trace")
llm_logger.add(
    LOG_DIR / "llm_trace.log",
    rotation="50 MB",
    retention="30 days",
    serialize=True,
    level="DEBUG",
)


@dataclass
class LLMJSONTrace:
    parsed: dict
    raw_response: str
    parse_error: str | None = None

    @property
    def valid(self) -> bool:
        return self.parse_error is None


class LLMClient:
    """OpenAI compatible client used by the structuring pipeline."""

    def __init__(self, config: dict | None = None):
        cfg = config or {}
        provider = cfg.get("provider", "qwen")
        provider = self._normalize_provider_name(provider)
        provider_cfg = cfg.get("providers", {}).get(provider, {})
        self._provider = provider
        self._supports_structured_outputs = bool(
            provider_cfg.get("supports_structured_outputs", provider in {"anthropic", "openai"})
        )
        self._structured_output_mode = provider_cfg.get(
            "structured_output_mode",
            "tool_use" if provider == "anthropic" else "json_object",
        )

        api_key = provider_cfg.get("api_key", "")
        if api_key.startswith("${") and api_key.endswith("}"):
            env_name = api_key[2:-1]
            api_key = os.environ.get(env_name, "")

        base_url = provider_cfg.get("base_url", "")
        self._model = provider_cfg.get("model", "qwen-plus")

        if not api_key:
            logger.error("Missing API key for LLM provider")
            raise ValueError("API key is required for LLM client")

        logger.info("LLM client initialized")
        logger.info(f"  Provider: {provider}")
        logger.info(f"  Model: {self._model}")
        logger.info(f"  Base URL: {base_url}")
        logger.info(f"  Structured Output Mode: {self._structured_output_mode}")
        logger.info(f"  API Key: {'***' + api_key[-4:] if api_key else '(empty)'}")

        self._client = OpenAI(api_key=api_key, base_url=base_url if base_url else None)

        logger.info("LLM client ready")

    def chat(self, messages: list[dict], temperature: float = 0.3, max_tokens: int | None = None) -> str:
        start_time = time.time()

        full_prompt_log = ""
        for message in messages:
            full_prompt_log += f"[{message['role']}]\n{message['content']}\n\n"

        llm_logger.info(f"LLM call model={self._model}, temp={temperature}")

        create_kwargs = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            create_kwargs["max_tokens"] = max_tokens
        thinking_body = self._thinking_extra_body()
        if thinking_body is not None:
            create_kwargs["extra_body"] = thinking_body
        if self._supports_structured_outputs and getattr(self, "_structured_output_mode", "json_object") == "json_object":
            create_kwargs["response_format"] = {"type": "json_object"}

        try:
            response = self._client.chat.completions.create(**create_kwargs)

            duration_ms = round((time.time() - start_time) * 1000, 2)
            content = response.choices[0].message.content or ""
            usage = response.usage

            logger.info(
                f"LLM completed ({self._model}): {duration_ms}ms | "
                f"Tokens(in/out): {usage.prompt_tokens}/{usage.completion_tokens}"
            )

            llm_logger.info(
                "\n--- LLM Call Complete ---\n"
                f"Model: {self._model} | Temp: {temperature} | Duration: {duration_ms}ms\n"
                f"Tokens: {usage.prompt_tokens} / {usage.completion_tokens}\n"
                f"\n--- FULL PROMPT ---\n{full_prompt_log}\n"
                f"\n--- FULL RESPONSE ---\n{content}\n"
            )

            return content

        except Exception as e:
            if self._supports_structured_outputs and getattr(self, "_structured_output_mode", "json_object") == "json_object" and self._is_structured_output_error(e):
                logger.warning(f"Structured output unsupported, retrying without response_format: {e}")
                llm_logger.warning(f"Structured output unsupported, retrying without response_format: {e}")
                try:
                    response = self._client.chat.completions.create(
                        model=self._model,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        **({"extra_body": thinking_body} if thinking_body is not None else {}),
                    )
                    duration_ms = round((time.time() - start_time) * 1000, 2)
                    content = response.choices[0].message.content or ""
                    usage = response.usage

                    logger.info(
                        f"LLM completed ({self._model}): {duration_ms}ms | "
                        f"Tokens(in/out): {usage.prompt_tokens}/{usage.completion_tokens}"
                    )

                    llm_logger.info(
                        "\n--- LLM Call Complete ---\n"
                        f"Model: {self._model} | Temp: {temperature} | Duration: {duration_ms}ms\n"
                        f"Tokens: {usage.prompt_tokens} / {usage.completion_tokens}\n"
                        f"\n--- FULL PROMPT ---\n{full_prompt_log}\n"
                        f"\n--- FULL RESPONSE ---\n{content}\n"
                    )

                    return content
                except Exception as fallback_error:
                    duration_ms = round((time.time() - start_time) * 1000, 2)
                    error_msg = f"LLM chat failed after structured-output fallback: model={self._model}, duration_ms={duration_ms}, error='{fallback_error}'"
                    logger.error(error_msg)
                    llm_logger.error(error_msg)
                    raise

        except Exception as e:
            duration_ms = round((time.time() - start_time) * 1000, 2)
            error_msg = f"LLM chat failed: model={self._model}, duration_ms={duration_ms}, error='{e}'"
            logger.error(error_msg)
            llm_logger.error(error_msg)
            raise

    def chat_with_tool(
        self,
        messages: list[dict],
        *,
        tool_name: str,
        tool_description: str,
        tool_parameters: dict,
        temperature: float = 0.3,
        max_tokens: int | None = None,
    ) -> LLMJSONTrace:
        logger.info(
            "LLM tool route requested: "
            f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
            f"supports_structured_outputs={self._supports_structured_outputs} "
            f"tool={tool_name} has_tools_payload={bool(tool_parameters)} has_tool_choice=True"
        )
        llm_logger.info(
            "LLM tool route requested: "
            f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
            f"supports_structured_outputs={self._supports_structured_outputs} "
            f"tool={tool_name} has_tools_payload={bool(tool_parameters)} has_tool_choice=True"
        )
        if not self._supports_structured_outputs or getattr(self, "_structured_output_mode", "json_object") != "tool_use":
            logger.info(
                "LLM tool route fallback to plain JSON: "
                f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
                f"tool={tool_name}"
            )
            llm_logger.info(
                "LLM tool route fallback to plain JSON: "
                f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
                f"tool={tool_name}"
            )
            raw = self.chat(messages, temperature=temperature, max_tokens=max_tokens)
            try:
                return LLMJSONTrace(parsed=self._parse_json_payload(raw), raw_response=raw)
            except json.JSONDecodeError as e:
                self._log_parse_failure(messages, raw, e)
                return LLMJSONTrace(parsed={}, raw_response=raw, parse_error=str(e))

        start_time = time.time()
        full_prompt_log = ""
        for message in messages:
            full_prompt_log += f"[{message['role']}]\n{message['content']}\n\n"
        cached_messages = self._apply_prompt_cache_markers(messages) if self._provider == "anthropic" else messages

        create_kwargs = {
            "model": self._model,
            "messages": cached_messages,
            "temperature": temperature,
            "tools": self._build_tool_defs(tool_name, tool_description, tool_parameters),
            "tool_choice": self._tool_choice_value(tool_name),
        }
        if max_tokens is not None:
            create_kwargs["max_tokens"] = max_tokens
        thinking_body = self._thinking_extra_body()
        if thinking_body is not None:
            create_kwargs["extra_body"] = thinking_body
        logger.info(
            "LLM tool route using tool schema: "
            f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
            f"tool={tool_name} tools_count={len(create_kwargs['tools'])} tool_choice={create_kwargs['tool_choice']}"
        )
        llm_logger.info(
            "LLM tool route using tool schema: "
            f"model={self._model} provider={self._provider} mode={self._structured_output_mode} "
            f"tool={tool_name} tools_count={len(create_kwargs['tools'])} tool_choice={create_kwargs['tool_choice']}"
        )

        try:
            response = self._client.chat.completions.create(**create_kwargs)
            duration_ms = round((time.time() - start_time) * 1000, 2)
            usage = response.usage
            message = response.choices[0].message
            tool_calls = getattr(message, "tool_calls", None) or []
            if not tool_calls:
                content = message.content or ""
                error = "LLM did not return a tool call"
                logger.warning(error)
                llm_logger.warning(
                    f"\n--- LLM Tool Call Missing ---\nModel: {self._model} | Temp: {temperature} | Duration: {duration_ms}ms\n"
                    f"Tokens: {usage.prompt_tokens} / {usage.completion_tokens}\n"
                    f"\n--- FULL PROMPT ---\n{full_prompt_log}\n"
                    f"\n--- FULL RESPONSE ---\n{content}\n"
                )
                return LLMJSONTrace(parsed={}, raw_response=content, parse_error=error)

            tool_call = tool_calls[0]
            arguments = getattr(tool_call.function, "arguments", "") or "{}"
            logger.info(
                "LLM tool call returned: "
                f"model={self._model} tool={tool_name} tool_call_name={getattr(tool_call.function, 'name', None)} "
                f"arguments_type={type(arguments).__name__}"
            )
            llm_logger.info(
                "LLM tool call returned: "
                f"model={self._model} tool={tool_name} tool_call_name={getattr(tool_call.function, 'name', None)} "
                f"arguments_type={type(arguments).__name__}"
            )
            parsed = json.loads(arguments)
            raw_response = arguments

            logger.info(
                f"LLM completed via tool ({self._model}): {duration_ms}ms | "
                f"Tokens(in/out): {usage.prompt_tokens}/{usage.completion_tokens}"
            )
            llm_logger.info(
                "\n--- LLM Tool Call Complete ---\n"
                f"Model: {self._model} | Temp: {temperature} | Duration: {duration_ms}ms\n"
                f"Tokens: {usage.prompt_tokens} / {usage.completion_tokens}\n"
                f"Tool: {tool_name}\n"
                f"\n--- FULL PROMPT ---\n{full_prompt_log}\n"
                f"\n--- TOOL ARGS ---\n{arguments}\n"
            )
            return LLMJSONTrace(parsed=parsed, raw_response=raw_response)
        except Exception as e:
            duration_ms = round((time.time() - start_time) * 1000, 2)
            error_msg = f"LLM tool chat failed: model={self._model}, duration_ms={duration_ms}, error='{e}'"
            logger.error(error_msg)
            llm_logger.error(error_msg)
            raise

    @staticmethod
    def _apply_prompt_cache_markers(messages: list[dict]) -> list[dict]:
        if not messages:
            return messages
        cached_messages = [dict(message) for message in messages]
        first = cached_messages[0]
        if first.get("role") == "system" and isinstance(first.get("content"), str):
            first["content"] = [
                {
                    "type": "text",
                    "text": first["content"],
                    "cache_control": {"type": "ephemeral"},
                }
            ]
        return cached_messages

    @staticmethod
    def _build_tool_defs(tool_name: str, tool_description: str, tool_parameters: dict) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool_name,
                    "description": tool_description,
                    "parameters": tool_parameters,
                },
                "cache_control": {"type": "ephemeral"},
            }
        ]

    def instructor_client(self):
        from instructor import from_openai

        return from_openai(self._client)

    def instructor_max_tokens(self) -> int:
        return int(getattr(self, "_instructor_max_tokens", 4096))

    def extract_json(self, messages: list[dict], temperature: float = 0.1, max_tokens: int | None = None) -> dict:
        return self.extract_json_with_trace(messages, temperature=temperature, max_tokens=max_tokens).parsed

    def extract_json_with_trace(self, messages: list[dict], temperature: float = 0.1, max_tokens: int | None = None) -> LLMJSONTrace:
        raw = self.chat(messages, temperature=temperature, max_tokens=max_tokens)
        try:
            return LLMJSONTrace(parsed=self._parse_json_payload(raw), raw_response=raw)
        except json.JSONDecodeError as e:
            self._log_parse_failure(messages, raw, e)
            return LLMJSONTrace(parsed={}, raw_response=raw, parse_error=str(e))

    @staticmethod
    def _parse_json_payload(raw: str) -> dict:
        text = raw.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
            raise json.JSONDecodeError("Top level JSON must be an object", text, 0)
        except json.JSONDecodeError:
            balanced = LLMClient._extract_first_json_object(text)
            if balanced is not None:
                parsed = json.loads(balanced)
                if isinstance(parsed, dict):
                    return parsed
            raise

    @staticmethod
    def _extract_first_json_object(text: str) -> str | None:
        start = text.find("{")
        if start < 0:
            return None

        depth = 0
        in_string = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_string:
                if escaped:
                    escaped = False
                    continue
                if ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]
        return None

    def _log_parse_failure(self, messages: list[dict], raw: str, error: json.JSONDecodeError) -> None:
        prompt_lines = []
        for message in messages:
            prompt_lines.append(f"[{message.get('role', 'unknown')}]\n{message.get('content', '')}\n")
        model = getattr(self, "_model", "unknown")
        llm_logger.error(
            "\n--- LLM JSON Parse Failure ---\n"
            f"Model: {model}\n"
            f"Error: {error}\n"
            f"Raw length: {len(raw)}\n"
            f"\n--- RAW RESPONSE ---\n{raw}\n"
            f"\n--- PROMPT ---\n{''.join(prompt_lines)}\n"
        )
        logger.warning(f"JSON parse failed: {error}, raw response length={len(raw)}")

    @staticmethod
    def _is_structured_output_error(error: Exception) -> bool:
        text = str(error).lower()
        return any(
            needle in text
            for needle in (
                "response_format",
                "json_schema",
                "json_object",
                "structured output",
                "unsupported parameter",
                "invalid request",
                "unrecognized request argument",
            )
        )

    @staticmethod
    def _normalize_provider_name(provider: str) -> str:
        aliases = {
            "claude": "anthropic",
            "anthropic": "anthropic",
            "openai": "openai",
            "qwen": "qwen",
        }
        return aliases.get(provider, provider)

    def _thinking_extra_body(self) -> dict | None:
        model = getattr(self, "_model", "")
        if isinstance(model, str) and model.startswith("glm-"):
            return {"thinking": {"type": "disabled"}}
        return None

    def _tool_choice_value(self, tool_name: str) -> dict | str:
        model = getattr(self, "_model", "")
        if isinstance(model, str) and model.startswith("glm-"):
            return "auto"
        return {"type": "function", "function": {"name": tool_name}}


__all__ = ["LLMClient", "LLMJSONTrace"]

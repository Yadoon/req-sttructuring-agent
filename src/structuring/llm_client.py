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
        provider_cfg = cfg.get("providers", {}).get(provider, {})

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
        logger.info(f"  API Key: {'***' + api_key[-4:] if api_key else '(empty)'}")

        self._client = OpenAI(api_key=api_key, base_url=base_url if base_url else None)

        logger.info("LLM client ready")

    def chat(self, messages: list[dict], temperature: float = 0.3) -> str:
        start_time = time.time()

        full_prompt_log = ""
        for message in messages:
            full_prompt_log += f"[{message['role']}]\n{message['content']}\n\n"

        llm_logger.info(f"LLM call model={self._model}, temp={temperature}")

        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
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

        except Exception as e:
            duration_ms = round((time.time() - start_time) * 1000, 2)
            error_msg = f"LLM chat failed: model={self._model}, duration_ms={duration_ms}, error='{e}'"
            logger.error(error_msg)
            llm_logger.error(error_msg)
            raise

    def extract_json(self, messages: list[dict], temperature: float = 0.1) -> dict:
        return self.extract_json_with_trace(messages, temperature=temperature).parsed

    def extract_json_with_trace(self, messages: list[dict], temperature: float = 0.1) -> LLMJSONTrace:
        raw = self.chat(messages, temperature=temperature)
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


__all__ = ["LLMClient", "LLMJSONTrace"]

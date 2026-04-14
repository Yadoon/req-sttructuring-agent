"""LLM 客户端 - 使用 OpenAI SDK (支持自定义 base_url,兼容 ccswitch 代理)"""

import json
import os
import time
import re
from pathlib import Path

from openai import OpenAI
from loguru import logger as app_logger, logger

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


class LLMClient:
    """LLM 调用封装。使用 OpenAI SDK,支持自定义 base_url(兼容 ccswitch 代理)。"""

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
            logger.error("❌ API Key 为空!请检查 .env 文件或环境变量配置")
            raise ValueError("API Key 不能为空,请配置环境变量")

        logger.info(f"LLM 客户端初始化:")
        logger.info(f"  Provider: {provider}")
        logger.info(f"  Model: {self._model}")
        logger.info(f"  Base URL: {base_url}")
        logger.info(f"  API Key: {'***' + api_key[-4:] if api_key else '(空)'}")

        # 使用 OpenAI SDK,支持自定义 base_url
        self._client = OpenAI(
            api_key=api_key,
            base_url=base_url if base_url else None
        )

        logger.info(f"✅ LLM 客户端初始化成功")

    def chat(self, messages: list[dict], temperature: float = 0.3) -> str:
        """发送 chat 请求,返回文本响应,并记录详细日志。"""
        start_time = time.time()

        full_prompt_log = ""
        for m in messages:
            full_prompt_log += f"[{m['role']}]\n{m['content']}\n\n"

        llm_logger.info(f"LLM 请求开始: model={self._model}, temp={temperature}")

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
                f"LLM 响应成功 ({self._model}): {duration_ms}ms | "
                f"Tokens(in/out): {usage.prompt_tokens}/{usage.completion_tokens}"
            )

            llm_logger.info(
                f"\n--- LLM Call Complete ---\n"
                f"Model: {self._model} | Temp: {temperature} | Duration: {duration_ms}ms\n"
                f"Tokens: {usage.prompt_tokens} / {usage.completion_tokens}\n"
                f"\n--- FULL PROMPT ---\n{full_prompt_log}\n"
                f"\n--- FULL RESPONSE ---\n{content}\n"
            )

            return content

        except Exception as e:
            duration_ms = round((time.time() - start_time) * 1000, 2)
            error_msg = f"LLM 调用失败: model={self._model}, duration_ms={duration_ms}, error='{e}'"
            logger.error(error_msg)
            llm_logger.error(error_msg)
            raise

    def extract_json(self, messages: list[dict], temperature: float = 0.1) -> dict:
        """发送请求并解析 JSON 响应。"""
        raw = self.chat(messages, temperature=temperature)

        try:
            return self._parse_json_payload(raw)
        except json.JSONDecodeError as e:
            logger.warning(f"JSON 解析失败: {e}, 原始响应: {raw[:200]}")
            return {}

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
            match = re.search(r"\{.*\}", text, re.S)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    return parsed
            raise

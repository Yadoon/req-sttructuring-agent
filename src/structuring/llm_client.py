"""LLM 客户端 — OpenAI 兼容模式（支持 Qwen/Anthropic/OpenAI）"""

import json
import os

from loguru import logger

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


class LLMClient:
    """
    LLM 调用封装。使用 OpenAI SDK 兼容模式，支持 Qwen (DashScope) 等 provider。
    """

    def __init__(self, config: dict | None = None):
        if OpenAI is None:
            raise ImportError("请安装 openai: pip install openai")

        cfg = config or {}
        provider = cfg.get("provider", "qwen")
        provider_cfg = cfg.get("providers", {}).get(provider, {})

        api_key = provider_cfg.get("api_key", "")
        # 支持 ${ENV_VAR} 替换
        if api_key.startswith("${") and api_key.endswith("}"):
            env_name = api_key[2:-1]
            api_key = os.environ.get(env_name, "")

        base_url = provider_cfg.get("base_url", "")
        self._model = provider_cfg.get("model", "qwen-plus")

        self._client = OpenAI(api_key=api_key, base_url=base_url)
        logger.info(f"LLM 客户端初始化: provider={provider}, model={self._model}")

    def chat(self, messages: list[dict], temperature: float = 0.3) -> str:
        """
        发送 chat 请求，返回文本响应。

        Args:
            messages: OpenAI chat format [{"role": "...", "content": "..."}]
            temperature: 生成温度

        Returns:
            模型响应文本
        """
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
            )
            content = response.choices[0].message.content or ""
            logger.debug(f"LLM 响应: {content[:100]}...")
            return content
        except Exception as e:
            logger.error(f"LLM 调用失败: {e}")
            raise

    def extract_json(self, messages: list[dict], temperature: float = 0.1) -> dict:
        """
        发送请求并解析 JSON 响应。

        Args:
            messages: OpenAI chat format
            temperature: 低温度保证结构化输出稳定

        Returns:
            解析后的 dict
        """
        raw = self.chat(messages, temperature=temperature)

        # 去掉可能的 markdown 包裹
        text = raw.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            logger.warning(f"JSON 解析失败: {e}, 原始响应: {raw[:200]}")
            return {}

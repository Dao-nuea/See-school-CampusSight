"""OpenAI-compatible client for Zhipu BigModel chat completions."""
from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

from app.config import Settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """An upstream LLM failure with a stable API/SSE error code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client: AsyncOpenAI | None = None

    def _get_client(self) -> AsyncOpenAI:
        if not self.settings.llm_api_key:
            raise LLMError(
                "LLM_NOT_CONFIGURED",
                "还没有配置 LLM_API_KEY。请把智谱 API Key 写入项目根目录的 .env 文件。",
            )
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key=self.settings.llm_api_key,
                base_url=self.settings.llm_base_url,
                timeout=self.settings.llm_timeout_seconds,
                max_retries=2,
            )
        return self._client

    @staticmethod
    def _thinking_disabled() -> dict[str, Any]:
        # GLM-4.6V-Flash supports toggling thinking. We use non-thinking mode
        # for faster replies; tool selection is driven by native tools.
        return {"thinking": {"type": "disabled"}}

    @staticmethod
    def _status_error(exc: APIStatusError) -> LLMError:
        """Map HTTP/business errors to user-friendly messages without leaking details."""
        business_code = ""
        try:
            payload = exc.response.json()
            error = payload.get("error") or {}
            business_code = str(error.get("code") or "")
        except Exception:
            pass
        if exc.status_code == 429:
            if business_code == "1305":
                return LLMError("LLM_OVERLOADED", "智谱免费模型当前访问量过大，请稍后重试。")
            if business_code == "1113":
                return LLMError("LLM_NO_BALANCE", "模型账户余额不足或暂无可用资源包，请先检查账户。")
            if business_code in {"1302", "1308"}:
                return LLMError("LLM_RATE_LIMITED", "模型请求过于频繁或达到限额，请稍后重试。")
            return LLMError("LLM_RATE_LIMITED", "模型服务暂时繁忙，请稍后重试。")
        if exc.status_code == 504:
            return LLMError("LLM_TIMEOUT", "模型响应超时，请稍后重试。")
        return LLMError("LLM_UPSTREAM_ERROR", "模型服务暂时不可用，请稍后重试。")

    async def plan(self, messages: list[dict], tools: list[dict]) -> dict:
        """Non-streaming tool-planning call; returns an assistant message dict."""
        client = self._get_client()
        try:
            response = await client.chat.completions.create(
                model=self.settings.llm_model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                stream=False,
                temperature=0.1,
                extra_body=self._thinking_disabled(),
            )
            message = response.choices[0].message
            return message.model_dump(exclude_none=True)
        except APITimeoutError as exc:
            raise LLMError("LLM_TIMEOUT", "模型响应超时，请稍后重试。") from exc
        except APIConnectionError as exc:
            raise LLMError("LLM_CONNECTION_ERROR", "无法连接模型服务，请检查网络后重试。") from exc
        except APIStatusError as exc:
            logger.warning("LLM status error: %s", exc.status_code)
            raise self._status_error(exc) from exc
        except LLMError:
            raise
        except Exception as exc:
            logger.exception("Unexpected LLM planning failure")
            raise LLMError("LLM_ERROR", "模型调用失败，请稍后重试。") from exc

    async def stream_answer(self, messages: list[dict]) -> AsyncIterator[str]:
        """Stream the final natural-language answer (tools intentionally disabled)."""
        client = self._get_client()
        try:
            stream = await client.chat.completions.create(
                model=self.settings.llm_model,
                messages=messages,
                stream=True,
                temperature=0.1,
                extra_body=self._thinking_disabled(),
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None)
                if content:
                    yield content
        except APITimeoutError as exc:
            raise LLMError("LLM_TIMEOUT", "模型响应超时，回答可能不完整，请重试。") from exc
        except APIConnectionError as exc:
            raise LLMError("LLM_CONNECTION_ERROR", "无法连接模型服务，请检查网络后重试。") from exc
        except APIStatusError as exc:
            logger.warning("LLM streaming status error: %s", exc.status_code)
            raise self._status_error(exc) from exc
        except LLMError:
            raise
        except Exception as exc:
            logger.exception("Unexpected LLM streaming failure")
            raise LLMError("LLM_ERROR", "模型调用失败，请稍后重试。") from exc


def get_llm_client(settings: Settings) -> LLMClient:
    return LLMClient(settings)

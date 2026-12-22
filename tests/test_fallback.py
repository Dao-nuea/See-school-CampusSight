import asyncio

import pytest

from app.config import get_settings
from app.services import agent
from app.services.llm import LLMError


class FailingPlanner:
    async def plan(self, messages, tools):
        raise LLMError("LLM_OVERLOADED", "平台过载")


class GoodPlanner:
    async def plan(self, messages, tools):
        return {"role": "assistant", "content": "", "tool_calls": []}


class FailingVision:
    async def stream_answer(self, messages):
        raise LLMError("LLM_RATE_LIMITED", "限流")
        yield ""  # makes this an async generator


class GoodVision:
    async def stream_answer(self, messages):
        yield "备用模型回答"


class PartialVision:
    async def stream_answer(self, messages):
        yield "部分"
        raise LLMError("LLM_TIMEOUT", "中途超时")


def test_planner_fallback_when_first_free_model_is_overloaded(monkeypatch):
    fake = {"bad": FailingPlanner(), "good": GoodPlanner()}
    monkeypatch.setattr(agent, "get_llm_client", lambda settings: fake[settings.llm_model])
    result, used = asyncio.run(
        agent.plan_with_fallback(["bad", "good"], [{"role": "user", "content": "hi"}], get_settings())
    )
    assert used == "good"
    assert result["tool_calls"] == []


def test_vision_fallback_when_first_free_model_is_rate_limited(monkeypatch):
    fake = {"bad": FailingVision(), "good": GoodVision()}
    monkeypatch.setattr(agent, "get_llm_client", lambda settings: fake[settings.llm_model])

    async def collect():
        return [chunk async for chunk in agent.stream_visible_with_fallback(["bad", "good"], [], get_settings())]

    assert asyncio.run(collect()) == ["备用模型回答"]


def test_vision_does_not_mix_partial_text_from_a_failing_model(monkeypatch):
    fake = {"partial": PartialVision(), "good": GoodVision()}
    monkeypatch.setattr(agent, "get_llm_client", lambda settings: fake[settings.llm_model])

    async def collect():
        return [chunk async for chunk in agent.stream_visible_with_fallback(["partial", "good"], [], get_settings())]

    with pytest.raises(LLMError) as excinfo:
        asyncio.run(collect())
    assert excinfo.value.code == "LLM_TIMEOUT"

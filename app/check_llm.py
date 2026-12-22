"""Connectivity check for the configured Zhipu models. Never prints the API key.

Run from the project root after putting LLM_API_KEY in .env:
    python -m app.check_llm
"""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path

from app.config import get_settings
from app.services.agent import _model_chain, plan_with_fallback, stream_visible_with_fallback
from app.services.llm import LLMError


async def run() -> int:
    settings = get_settings()
    if not settings.llm_api_key.strip():
        print("LLM_API_KEY 为空：请先把智谱 API Key 填到项目根目录的 .env 文件中。")
        return 1

    planner_models = _model_chain(
        settings.llm_planner_model, settings.llm_planner_fallback_models, settings.llm_model
    )
    vision_models = _model_chain(
        settings.llm_vision_model, settings.llm_vision_fallback_models, settings.llm_model
    )
    print("工具规划模型链：", " → ".join(planner_models))
    print("最终回答模型链：", " → ".join(vision_models))

    passed = True
    try:
        planned, used_planner = await plan_with_fallback(
            planner_models,
            [{"role": "user", "content": "今天天气怎么样？需要带伞吗？"}],
            settings,
        )
        calls = planned.get("tool_calls") or []
        names = []
        for call in calls:
            fn = call.get("function") or {}
            names.append(fn.get("name") or "?")
        print("1) Function Calling 检查：", "通过" if names else "模型没有调用工具", f"（实际模型：{used_planner}）")
        print("   工具调用：", ", ".join(names) if names else "（未调用）")
        passed = passed and bool(names)
    except LLMError as exc:
        print(f"1) Function Calling 检查失败：{exc.code} - {exc.message}")
        passed = False

    sample = Path(__file__).resolve().parent.parent / "samples" / "校园路牌示例.jpg"
    if sample.is_file():
        encoded = base64.b64encode(sample.read_bytes()).decode("ascii")
        content = [
            {"type": "text", "text": "只读图片中最主要的一行文字，并简短回答。"},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
        ]
    else:
        content = "请只回复：连接成功。"
    try:
        pieces: list[str] = []
        async for visible in stream_visible_with_fallback(
            vision_models, [{"role": "user", "content": content}], settings
        ):
            pieces.append(visible)
        answer = "".join(pieces).strip()
        print("2) 视觉回答流式检查：", "通过" if answer else "未返回内容")
        if answer:
            print("   模型回复：", answer[:160].replace("\n", " "))
        passed = passed and bool(answer)
    except LLMError as exc:
        print(f"2) 视觉回答检查失败：{exc.code} - {exc.message}")
        passed = False

    print("结果：", "全部通过" if passed else "有检查未通过")
    return 0 if passed else 1


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()

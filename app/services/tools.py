"""Function Calling tool definitions and server-side execution."""
from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, select

from app.config import Settings
from app.models import CampusPlace, RouteHint
from app.services.rag import search_knowledge
from app.services.weather import fetch_weather

logger = logging.getLogger(__name__)


class WeatherArgs(BaseModel):
    city: str | None = Field(default=None, max_length=60)
    date: str | None = Field(default=None, max_length=10)


class RouteArgs(BaseModel):
    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)


class KnowledgeArgs(BaseModel):
    query: str = Field(min_length=1, max_length=500)


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "查询指定城市或默认校区城市的天气，包括天气状况、最高/最低温度和降水概率。用户问天气、要不要带伞时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "城市名称，例如武汉；用户没有明确说城市时不要填写，服务端会使用默认城市。"},
                    "date": {"type": "string", "description": "可选日期，格式 YYYY-MM-DD，默认今天。"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_accessible_route",
            "description": "根据预置的校园无障碍路线数据，查询两个校园地点之间的路线要点。仅在用户问校园内怎么走时调用；不是实时导航。",
            "parameters": {
                "type": "object",
                "properties": {
                    "origin": {"type": "string", "description": "起点，例如图书馆。"},
                    "destination": {"type": "string", "description": "终点，例如教学楼。"},
                },
                "required": ["origin", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_campus_knowledge",
            "description": "在本地校园无障碍 FAQ 中检索相关片段，例如无障碍入口、电梯、卫生间、求助渠道等。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "简短的关键词或问题，例如：图书馆 无障碍入口。"},
                },
                "required": ["query"],
            },
        },
    },
]


def tool_error(error: str, message: str) -> dict:
    return {"ok": False, "error": error, "message": message, "summary": message}


def _find_place(db: Session, raw_name: str) -> CampusPlace | None:
    name = raw_name.strip()
    places = db.exec(select(CampusPlace)).all()
    for place in places:
        if place.name == name:
            return place
    for place in places:
        if name and (name in place.name or place.name in name):
            return place
    return None


def _route_tool(db: Session, args: RouteArgs) -> dict:
    origin = _find_place(db, args.origin)
    destination = _find_place(db, args.destination)
    if origin is None or destination is None:
        missing = args.origin if origin is None else args.destination
        return tool_error("place_not_found", f"未找到校园地点“{missing}”，请换一个地点名称再试。")
    if origin.id == destination.id:
        return tool_error("same_place", "起点和终点相同，请提供两个不同的校园地点。")

    route = db.exec(
        select(RouteHint)
        .where(RouteHint.origin_place_id == origin.id)
        .where(RouteHint.destination_place_id == destination.id)
    ).first()
    if route is None:
        return {
            "ok": True,
            "found": False,
            "origin": origin.name,
            "destination": destination.name,
            "steps": [],
            "note": "当前没有该路线的预置无障碍数据，请咨询现场工作人员。",
            "summary": f"暂无从{origin.name}到{destination.name}的路线数据。",
        }

    try:
        steps = json.loads(route.steps)
        if not isinstance(steps, list):
            steps = [str(steps)]
    except (TypeError, json.JSONDecodeError):
        steps = [line for line in route.steps.splitlines() if line.strip()]

    return {
        "ok": True,
        "found": True,
        "origin": origin.name,
        "destination": destination.name,
        "steps": [str(step) for step in steps],
        "note": route.note or "基于预置校园数据，非实时导航；请以现场标识和工作人员指引为准。",
        "summary": f"找到从{origin.name}到{destination.name}的路线（{len(steps)}步，非实时导航）。",
    }


def _knowledge_tool(db: Session, args: KnowledgeArgs) -> dict:
    results = search_knowledge(db, args.query, k=3)
    if results:
        summary = f"找到 {len(results)} 条校园知识。"
    else:
        summary = "未找到相关校园知识。"
    return {"ok": True, "found": bool(results), "results": results, "summary": summary}


async def execute_tool(name: str, arguments: dict | str | None, db: Session, settings: Settings) -> dict:
    """Validate a model-produced tool call and execute an allow-listed tool."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            return tool_error("invalid_arguments", "工具参数不是合法 JSON。")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return tool_error("invalid_arguments", "工具参数必须是对象。")

    try:
        if name == "get_weather":
            args = WeatherArgs.model_validate(arguments)
            return await fetch_weather(settings, city=args.city, date=args.date)
        if name == "get_accessible_route":
            args = RouteArgs.model_validate(arguments)
            return _route_tool(db, args)
        if name == "search_campus_knowledge":
            args = KnowledgeArgs.model_validate(arguments)
            return _knowledge_tool(db, args)
    except ValidationError as exc:
        logger.info("Tool argument validation failed for %s: %s", name, exc)
        return tool_error("invalid_arguments", "工具参数格式不正确，请检查后重试。")
    except Exception as exc:  # Keep tool failures from crashing the SSE stream.
        logger.exception("Unexpected tool failure: %s", name)
        return tool_error("tool_failed", f"工具 {name} 暂时不可用。")
    return tool_error("unknown_tool", f"未授权的工具：{name}")

"""SSE chat endpoint: persist user input, run agent, stream events."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select

from app.config import Settings, get_settings
from app.db import engine, get_db
from app.errors import api_error
from app.models import ChatSession, ImageAsset, Message
from app.schemas import ChatRequest
from app.services.agent import stream_agent_response

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("")
def chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    text = payload.text.strip()
    if not text:
        api_error(422, "VALIDATION_ERROR", "消息内容不能为空。")

    session = db.get(ChatSession, payload.session_id)
    if session is None:
        api_error(404, "SESSION_NOT_FOUND", "会话不存在。")

    if payload.image_id is not None and db.get(ImageAsset, payload.image_id) is None:
        api_error(404, "IMAGE_NOT_FOUND", "关联的图片不存在。")

    has_previous_user_message = db.exec(
        select(Message)
        .where(Message.session_id == payload.session_id)
        .where(Message.role == "user")
        .limit(1)
    ).first() is not None

    user_message = Message(
        session_id=payload.session_id,
        role="user",
        content=text,
        image_id=payload.image_id,
        input_mode=payload.input_mode,
    )
    db.add(user_message)

    if not has_previous_user_message and session.title == "新对话":
        # Give the sidebar a readable title without blocking PATCH renaming.
        session.title = text[:20] + ("…" if len(text) > 20 else "")
    session.updated_at = datetime.now(timezone.utc)
    db.add(session)
    db.commit()
    db.refresh(user_message)

    session_id = payload.session_id
    user_message_id = user_message.id
    image_id = payload.image_id

    async def event_generator():
        with Session(engine) as stream_db:
            try:
                async for event, data in stream_agent_response(
                    db=stream_db,
                    settings=settings,
                    session_id=session_id,
                    user_message_id=user_message_id,
                    user_text=text,
                    image_id=image_id,
                ):
                    yield _sse(event, data)
            except asyncio.CancelledError:
                raise

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )

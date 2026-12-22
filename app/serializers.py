"""Conversions from database rows to API response models."""
from __future__ import annotations

import json
from typing import Any

from app.models import ChatSession, ImageAsset, Message
from app.schemas import ImageAssetOut, MessageOut, SessionOut


def _parse_trace(raw: str | None) -> list[dict[str, Any]] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if isinstance(value, list):
        return value
    return None


def message_out(message: Message) -> MessageOut:
    return MessageOut(
        id=message.id,
        session_id=message.session_id,
        role=message.role,
        content=message.content,
        image_id=message.image_id,
        input_mode=message.input_mode,
        tool_trace=_parse_trace(message.tool_trace),
        created_at=message.created_at,
        image_url=f"/api/images/{message.image_id}" if message.image_id else None,
    )


def session_out(session: ChatSession) -> SessionOut:
    return SessionOut.model_validate(session)


def image_out(asset: ImageAsset) -> ImageAssetOut:
    return ImageAssetOut(
        id=asset.id,
        original_name=asset.original_name,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        width=asset.width,
        height=asset.height,
        created_at=asset.created_at,
        url=f"/api/images/{asset.id}",
    )

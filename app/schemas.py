"""Pydantic request/response models for the public API."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=100)


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ImageAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_name: str
    mime_type: str
    size_bytes: int
    width: int
    height: int
    created_at: datetime
    url: str


class MessageOut(BaseModel):
    id: int
    session_id: int
    role: str
    content: str
    image_id: int | None = None
    input_mode: str | None = None
    tool_trace: list[dict[str, Any]] | None = None
    created_at: datetime
    image_url: str | None = None


class SessionDetail(SessionOut):
    messages: list[MessageOut] = Field(default_factory=list)


class ChatRequest(BaseModel):
    session_id: int
    text: str = Field(min_length=1, max_length=2000)
    image_id: int | None = None
    input_mode: Literal["text", "voice"] = "text"


class HealthOut(BaseModel):
    status: str
    version: str

"""SQLModel data models for CampusSight."""
from datetime import datetime, timezone

from sqlalchemy import Index, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Timezone-aware UTC timestamp (required by SQLModel's datetime type)."""
    return datetime.now(timezone.utc)


class ChatSession(SQLModel, table=True):
    __tablename__ = "session"

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(default="新对话", max_length=100)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    __tablename__ = "message"
    __table_args__ = (
        Index("ix_message_session_created", "session_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="session.id", index=True)
    role: str = Field(max_length=16)  # user | assistant
    content: str
    image_id: int | None = Field(default=None, foreign_key="image_asset.id")
    input_mode: str | None = Field(default=None, max_length=8)  # text | voice
    tool_trace: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=utcnow)


class ImageAsset(SQLModel, table=True):
    __tablename__ = "image_asset"

    id: int | None = Field(default=None, primary_key=True)
    stored_name: str = Field(max_length=100, unique=True, index=True)
    original_name: str = Field(max_length=255)
    mime_type: str = Field(default="image/jpeg", max_length=50)
    size_bytes: int
    width: int
    height: int
    created_at: datetime = Field(default_factory=utcnow)


class CampusPlace(SQLModel, table=True):
    __tablename__ = "campus_place"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=100, unique=True, index=True)
    category: str = Field(default="other", max_length=50)
    description: str = ""
    accessible_note: str = ""
    location_hint: str = ""
    updated_at: datetime = Field(default_factory=utcnow)


class RouteHint(SQLModel, table=True):
    __tablename__ = "route_hint"
    __table_args__ = (
        UniqueConstraint("origin_place_id", "destination_place_id", name="uq_route_pair"),
    )

    id: int | None = Field(default=None, primary_key=True)
    origin_place_id: int = Field(foreign_key="campus_place.id", index=True)
    destination_place_id: int = Field(foreign_key="campus_place.id", index=True)
    steps: str = ""
    note: str = ""
    updated_at: datetime = Field(default_factory=utcnow)


class FaqChunk(SQLModel, table=True):
    __tablename__ = "faq_chunk"

    id: int | None = Field(default=None, primary_key=True)
    source: str = Field(max_length=100)
    title: str = Field(max_length=200)
    content: str
    created_at: datetime = Field(default_factory=utcnow)

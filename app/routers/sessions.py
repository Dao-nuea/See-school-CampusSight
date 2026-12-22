"""Session CRUD and message history endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session, select

from app.config import Settings, get_settings
from app.db import get_db
from app.errors import api_error
from app.models import ChatSession, ImageAsset, Message
from app.schemas import SessionCreate, SessionDetail, SessionOut, SessionUpdate
from app.serializers import message_out, session_out
from app.services.storage import delete_stored_image

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _get_session_or_404(db: Session, session_id: int) -> ChatSession:
    session = db.get(ChatSession, session_id)
    if session is None:
        api_error(404, "SESSION_NOT_FOUND", "会话不存在。")
    return session


@router.post("", response_model=SessionOut, status_code=201)
def create_session(payload: SessionCreate | None = None, db: Session = Depends(get_db)):
    title = "新对话"
    if payload and payload.title and payload.title.strip():
        title = payload.title.strip()
    session = ChatSession(title=title)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session_out(session)


@router.get("", response_model=list[SessionOut])
def list_sessions(db: Session = Depends(get_db)):
    sessions = db.exec(select(ChatSession).order_by(ChatSession.updated_at.desc())).all()
    return [session_out(item) for item in sessions]


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: int, db: Session = Depends(get_db)):
    session = _get_session_or_404(db, session_id)
    messages = db.exec(
        select(Message)
        .where(Message.session_id == session_id)
        .order_by(Message.created_at, Message.id)
    ).all()
    return SessionDetail(
        **session_out(session).model_dump(),
        messages=[message_out(m) for m in messages],
    )


@router.patch("/{session_id}", response_model=SessionOut)
def rename_session(session_id: int, payload: SessionUpdate, db: Session = Depends(get_db)):
    session = _get_session_or_404(db, session_id)
    title = payload.title.strip()
    if not title:
        api_error(422, "VALIDATION_ERROR", "会话标题不能为空。")
    session.title = title
    db.add(session)
    db.commit()
    db.refresh(session)
    return session_out(session)


@router.delete("/{session_id}", status_code=204)
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    session = _get_session_or_404(db, session_id)
    messages = db.exec(select(Message).where(Message.session_id == session_id)).all()
    image_ids = {m.image_id for m in messages if m.image_id is not None}

    for message in messages:
        db.delete(message)
    db.flush()

    stored_to_delete: list[str] = []
    for image_id in image_ids:
        still_used = db.exec(
            select(Message).where(Message.image_id == image_id).limit(1)
        ).first()
        if still_used is not None:
            continue
        asset = db.get(ImageAsset, image_id)
        if asset is not None:
            stored_to_delete.append(asset.stored_name)
            db.delete(asset)

    db.delete(session)
    db.commit()
    for stored_name in stored_to_delete:
        delete_stored_image(settings.upload_dir, stored_name)
    return Response(status_code=204)

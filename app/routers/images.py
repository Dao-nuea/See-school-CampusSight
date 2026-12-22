"""Image upload and retrieval endpoints."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.errors import api_error
from app.models import ImageAsset
from app.schemas import ImageAssetOut
from app.serializers import image_out
from app.services.storage import (
    StorageError,
    delete_stored_image,
    get_stored_image_path,
    process_and_save_image,
)

router = APIRouter(prefix="/images", tags=["images"])


@router.post("", response_model=ImageAssetOut, status_code=201)
async def upload_image(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    await file.close()
    try:
        meta = process_and_save_image(
            data=data,
            original_name=file.filename,
            upload_dir=settings.upload_dir,
            max_upload_mb=settings.max_upload_mb,
        )
    except StorageError as exc:
        api_error(exc.status_code, exc.code, exc.message)

    asset = ImageAsset(**meta)
    try:
        db.add(asset)
        db.commit()
        db.refresh(asset)
    except Exception:
        db.rollback()
        delete_stored_image(settings.upload_dir, meta["stored_name"])
        raise
    return image_out(asset)


@router.get("/{image_id}")
def get_image(
    image_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    asset = db.get(ImageAsset, image_id)
    if asset is None:
        api_error(404, "IMAGE_NOT_FOUND", "图片不存在。")
    try:
        path = get_stored_image_path(settings.upload_dir, asset.stored_name)
    except ValueError:
        path = None
    if path is None or not Path(path).is_file():
        api_error(404, "IMAGE_NOT_FOUND", "图片文件不存在。")
    return FileResponse(
        path,
        media_type=asset.mime_type,
        headers={"Cache-Control": "private, max-age=3600"},
    )

"""Safe image validation, re-encoding and local storage helpers."""
from __future__ import annotations

import io
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError

# Reject giant decompression-bomb style files before doing work.
Image.MAX_IMAGE_PIXELS = 40_000_000

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_SIDE = 1600
JPEG_QUALITY = 85


class StorageError(Exception):
    """Base class for validation/storage errors that map to HTTP responses."""

    code = "IMAGE_ERROR"
    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ImageTooLargeError(StorageError):
    code = "IMAGE_TOO_LARGE"
    status_code = 413


class InvalidImageError(StorageError):
    code = "UNSUPPORTED_MEDIA_TYPE"
    status_code = 415


def _safe_original_name(name: str | None) -> str:
    value = (name or "image").replace("\\", "/").split("/")[-1].strip()
    value = value.replace("\x00", "")[:255]
    return value or "image"


def process_and_save_image(
    data: bytes,
    original_name: str | None,
    upload_dir: str | Path,
    max_upload_mb: int,
) -> dict:
    """Validate, re-encode to JPEG (EXIF removed), rescale and save.

    Returns metadata suitable for constructing an ImageAsset.
    Raises StorageError subclasses for expected client errors.
    """
    if not data:
        raise InvalidImageError("图片文件为空。")
    if len(data) > max_upload_mb * 1024 * 1024:
        raise ImageTooLargeError(f"图片不能超过 {max_upload_mb} MB。")

    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ALLOWED_FORMATS:
                raise InvalidImageError("仅支持 JPEG、PNG、WebP 图片。")
            if im.width * im.height > 30_000_000:
                raise InvalidImageError("图片分辨率过大，请压缩后再上传。")
            im.load()

            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                rgba = im.convert("RGBA")
                background = Image.new("RGB", rgba.size, (255, 255, 255))
                background.paste(rgba, mask=rgba.getchannel("A"))
                rgb = background
            else:
                rgb = im.convert("RGB")

            rgb.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)

            out = io.BytesIO()
            # Re-encoding without exif bytes strips metadata such as GPS.
            rgb.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            width, height = rgb.size
    except StorageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError("无法解析该图片，请使用 JPEG、PNG 或 WebP 图片。") from exc

    upload_path = Path(upload_dir)
    upload_path.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.jpg"
    final_path = upload_path / stored_name
    try:
        final_path.write_bytes(out.getvalue())
    except OSError as exc:
        raise StorageError("图片保存失败，请稍后重试。") from exc

    return {
        "stored_name": stored_name,
        "original_name": _safe_original_name(original_name),
        "mime_type": "image/jpeg",
        "size_bytes": len(out.getvalue()),
        "width": width,
        "height": height,
    }


def get_stored_image_path(upload_dir: str | Path, stored_name: str) -> Path:
    """Resolve a stored filename inside upload_dir, rejecting path traversal."""
    base = Path(upload_dir).resolve()
    candidate = (base / stored_name).resolve()
    if candidate.parent != base:
        raise ValueError("invalid stored image path")
    return candidate


def delete_stored_image(upload_dir: str | Path, stored_name: str) -> None:
    try:
        get_stored_image_path(upload_dir, stored_name).unlink(missing_ok=True)
    except (OSError, ValueError):
        # Deletion is best effort; orphan cleanup can be added later.
        pass

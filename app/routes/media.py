from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.config import get_config
from app.db.models import Media
from app.exceptions import BadRequestError, FfmpegError, NotFoundError
from app.routes import AUTH, Db, UserId, Worker, allowed_input, allowed_output_dir, start_job
from app.schemas.jobs import JobOut
from app.schemas.media import FetchRequest, MediaOut, RegisterPathRequest
from app.services.ffmpeg import run_ffmpeg
from app.services.jobs import get_media, register_media
from app.services.presets import get_preset
from app.services.storage import unique_path

router = APIRouter(prefix="/media", tags=["media"], dependencies=AUTH)


@router.post("")
def upload(
    file: UploadFile, user_id: UserId, db: Db, source: Literal["upload", "tab-record"] = Form("upload")
) -> MediaOut:
    uploads = get_config().data_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    name = Path(file.filename or "").name or "upload.mp4"
    dest = unique_path(uploads, name)
    try:
        with dest.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        media = register_media(db, user_id=user_id, path=dest, source=source)
    except FfmpegError as exc:
        dest.unlink(missing_ok=True)
        raise BadRequestError(f"Not a readable media file: {name}") from exc
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return MediaOut.model_validate(media)


@router.post("/path")
def register_path(req: RegisterPathRequest, user_id: UserId, db: Db) -> MediaOut:
    path = allowed_input(req.path)
    if not path.is_file():
        raise NotFoundError(f"Not a file: {path}")
    try:
        media = register_media(db, user_id=user_id, path=path, source="path")
    except FfmpegError as exc:
        raise BadRequestError(f"Not a readable media file: {path}") from exc
    return MediaOut.model_validate(media)


@router.post("/fetch")
def fetch(req: FetchRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    out = allowed_output_dir(req.output_dir) if req.output_dir else get_config().data_dir / "outputs"
    params: dict[str, Any] = {"url": str(req.url)}
    if req.preset_id is not None:
        params["preset_id"] = get_preset(db, user_id, req.preset_id).id
    return start_job(db, worker, user_id=user_id, kind="fetch", params=params, media_id=None, output_dir=out)


@router.get("")
def list_media(user_id: UserId, db: Db) -> list[MediaOut]:
    rows = db.scalars(select(Media).where(Media.user_id == user_id).order_by(Media.id.desc()))
    return [MediaOut.model_validate(m) for m in rows]


@router.get("/{media_id}")
def read_media(media_id: int, user_id: UserId, db: Db) -> MediaOut:
    return MediaOut.model_validate(get_media(db, user_id, media_id))


@router.get("/{media_id}/file")
def media_file(media_id: int, user_id: UserId, db: Db) -> FileResponse:
    path = Path(get_media(db, user_id, media_id).path)
    if not path.is_file():
        raise NotFoundError(f"File is gone: {path}")
    return FileResponse(path)


@router.get("/{media_id}/thumb")
def media_thumb(media_id: int, user_id: UserId, db: Db) -> FileResponse:
    media = get_media(db, user_id, media_id)
    thumb = get_config().data_dir / "thumbs" / f"{media.id}.jpg"
    if not thumb.exists():
        thumb.parent.mkdir(parents=True, exist_ok=True)
        tmp = thumb.with_name(f"{media.id}-{uuid.uuid4().hex}.jpg")  # rename into place: never serve a partial file
        seek = f"{(media.duration_s or 0) * 0.1:.3f}"
        try:
            run_ffmpeg(["-ss", seek, "-i", media.path, "-frames:v", "1", "-vf", "scale=320:-2", str(tmp)])
            os.replace(tmp, thumb)
        except FfmpegError as exc:
            raise BadRequestError(f"Cannot make a thumbnail for media {media.id}: {exc}") from exc
        finally:
            tmp.unlink(missing_ok=True)
    return FileResponse(thumb, media_type="image/jpeg")

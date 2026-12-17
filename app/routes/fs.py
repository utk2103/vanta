from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from app.config import get_config
from app.routes import AUTH, Db, UserId
from app.schemas.fs import DefaultOutput, FsListing
from app.services.jobs import get_media
from app.services.storage import default_output_dir, list_dirs

router = APIRouter(prefix="/fs", tags=["fs"], dependencies=AUTH)


@router.get("/list")
def list_folders(path: str | None = None) -> FsListing:
    cfg = get_config()
    roots = [*cfg.allowed_roots, cfg.data_dir / "outputs"]  # Ruling 10: DATA_DIR/outputs is a valid output root
    return list_dirs(Path(path) if path else roots[0], roots)


@router.get("/default-output")
def default_output(media_id: int, op: str, user_id: UserId, db: Db, aspect: str | None = None) -> DefaultOutput:
    src = Path(get_media(db, user_id, media_id).path)
    return DefaultOutput(path=str(default_output_dir(src, op, data_dir=get_config().data_dir, aspect=aspect)))

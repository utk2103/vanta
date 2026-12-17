"""Shared route dependencies."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import get_config
from app.db.session import get_db
from app.exceptions import BadRequestError
from app.schemas.jobs import JobOut
from app.services.auth import require_token
from app.services.jobs import create_job, get_media
from app.services.storage import resolve_allowed
from app.services.worker import JobWorker


def get_worker(request: Request) -> JobWorker:
    worker: JobWorker = request.app.state.worker
    return worker


UserId = Annotated[str, Depends(require_token)]
Db = Annotated[Session, Depends(get_db)]
Worker = Annotated[JobWorker, Depends(get_worker)]
AUTH = [Depends(require_token)]


def allowed_input(path: str) -> Path:
    return resolve_allowed(path, get_config().allowed_roots)


def allowed_output_dir(path: str) -> Path:
    """Ruling 10: outputs may go under allowed_roots or DATA_DIR/outputs (the default for uploads/captures)."""
    cfg = get_config()
    return resolve_allowed(path, [*cfg.allowed_roots, cfg.data_dir / "outputs"])


def validate_params(model: type[BaseModel], raw: dict[str, Any]) -> dict[str, Any]:
    try:
        return model.model_validate(raw).model_dump(mode="json")
    except ValidationError as exc:
        raise BadRequestError(str(exc)) from exc


def start_job(
    db: Session,
    worker: JobWorker,
    *,
    user_id: str,
    kind: str,
    params: dict[str, Any],
    media_id: int | None,
    output_dir: Path | None,
) -> JobOut:
    if media_id is not None:
        get_media(db, user_id, media_id)
    job = create_job(
        db,
        user_id=user_id,
        kind=kind,
        params=params,
        input_media_id=media_id,
        output_dir=str(output_dir) if output_dir else None,
        origin="server",
    )
    worker.submit(job.id)
    return JobOut.model_validate(job)

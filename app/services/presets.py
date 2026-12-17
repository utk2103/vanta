from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Preset
from app.exceptions import ConflictError, NotFoundError
from app.schemas.presets import PresetIn

_COMPRESS_20 = {"op": "compress", "params": {"mode": "target_size", "max_mb": 20}}
DEFAULTS: dict[str, list[dict[str, Any]]] = {
    "under-20mb": [_COMPRESS_20],
    "ig-square": [{"op": "reframe", "params": {"aspect": "1:1", "mode": "smart"}}, _COMPRESS_20],
    "analyse": [{"op": "analyze", "params": {}}],
}


def list_presets(db: Session, user_id: str) -> list[Preset]:
    return list(db.scalars(select(Preset).where(Preset.user_id == user_id).order_by(Preset.id)))


def get_preset(db: Session, user_id: str, preset_id: int) -> Preset:
    preset = db.get(Preset, preset_id)
    if preset is None or preset.user_id != user_id:
        raise NotFoundError(f"Preset {preset_id} not found")
    return preset


def create_preset(db: Session, user_id: str, data: PresetIn) -> Preset:
    preset = Preset(user_id=user_id, name=data.name, steps=[s.model_dump(mode="json") for s in data.steps])
    db.add(preset)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Preset {data.name!r} already exists") from exc
    db.refresh(preset)
    return preset


def delete_preset(db: Session, user_id: str, preset_id: int) -> None:
    db.delete(get_preset(db, user_id, preset_id))
    db.commit()


def seed_defaults(db: Session, user_id: str) -> int:
    """Seeds the default presets only for a user with no presets at all, so deleted defaults stay deleted."""
    if db.scalar(select(Preset.id).where(Preset.user_id == user_id).limit(1)) is not None:
        return 0
    db.add_all(Preset(user_id=user_id, name=name, steps=steps) for name, steps in DEFAULTS.items())
    db.commit()
    return len(DEFAULTS)

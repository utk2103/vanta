from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_config
from app.routes import AUTH, Db, UserId, Worker, allowed_output_dir, start_job, validate_params
from app.schemas.common import ParamsModel
from app.schemas.jobs import JobOut
from app.schemas.operations import CompressParams, ReframeParams
from app.schemas.presets import PresetIn, PresetOut, PresetRunRequest
from app.services import presets
from app.services.jobs import get_media
from app.services.storage import default_output_dir

# analyze takes no params: the bare ParamsModel forbids any
STEP_PARAMS: dict[str, type[BaseModel]] = {"compress": CompressParams, "reframe": ReframeParams, "analyze": ParamsModel}

router = APIRouter(prefix="/presets", tags=["presets"], dependencies=AUTH)


@router.get("")
def list_presets(user_id: UserId, db: Db) -> list[PresetOut]:
    return [PresetOut.model_validate(p) for p in presets.list_presets(db, user_id)]


@router.post("", status_code=201)
def create_preset(data: PresetIn, user_id: UserId, db: Db) -> PresetOut:
    for step in data.steps:
        validate_params(STEP_PARAMS[step.op], step.params)
    return PresetOut.model_validate(presets.create_preset(db, user_id, data))


@router.delete("/{preset_id}", status_code=204)
def delete_preset(preset_id: int, user_id: UserId, db: Db) -> None:
    presets.delete_preset(db, user_id, preset_id)


@router.post("/{preset_id}/run")
def run_preset(preset_id: int, req: PresetRunRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    """Runs a preset on one media; the preset's steps are the params. Blank output_dir -> server default."""
    preset = presets.get_preset(db, user_id, preset_id)
    if req.output_dir:
        out = allowed_output_dir(req.output_dir)
    else:
        media = get_media(db, user_id, req.media_id)
        out = default_output_dir(Path(media.path), "preset", data_dir=get_config().data_dir)
    params = {"preset_id": preset.id, "steps": preset.steps}
    return start_job(db, worker, user_id=user_id, kind="preset", params=params, media_id=req.media_id, output_dir=out)

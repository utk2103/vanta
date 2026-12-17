from __future__ import annotations

from importlib.util import find_spec

from fastapi import APIRouter

from app.config import get_config
from app.exceptions import CapabilityUnavailableError
from app.routes import AUTH, Db, UserId, Worker, allowed_output_dir, start_job
from app.schemas.capture import CaptureRequest
from app.schemas.jobs import JobOut
from app.services.capture import INSTALL_HINT
from app.services.presets import get_preset

router = APIRouter(tags=["capture"], dependencies=AUTH)

@router.post("/capture")
def capture(req: CaptureRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    if find_spec("playwright") is None:
        raise CapabilityUnavailableError(INSTALL_HINT)
    out = allowed_output_dir(req.output_dir) if req.output_dir else get_config().data_dir / "outputs"
    params = req.params.model_dump(mode="json")
    if req.preset_id is not None:
        params["preset_id"] = get_preset(db, user_id, req.preset_id).id
    return start_job(db, worker, user_id=user_id, kind="capture", params=params, media_id=None, output_dir=out)

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.exceptions import BadRequestError, NotFoundError
from app.routes import AUTH, Db, UserId, Worker, allowed_input, allowed_output_dir, start_job, validate_params
from app.schemas.common import ParamsModel
from app.schemas.jobs import JobOut
from app.schemas.operations import BatchRequest, CompressParams, ReframeParams
from app.services.batch import is_within
from app.services.presets import get_preset

router = APIRouter(prefix="/batch", tags=["batch"], dependencies=AUTH)

# analyze takes no params: the bare ParamsModel (extra="forbid") accepts only {}.
PARAMS: dict[str, type[BaseModel]] = {"compress": CompressParams, "reframe": ReframeParams, "analyze": ParamsModel}


@router.post("")
def create_batch(req: BatchRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    root = allowed_input(req.root)
    if not root.is_dir():
        raise NotFoundError(f"Not a directory: {root}")
    out = allowed_output_dir(req.output_dir)
    if is_within(root, out):
        raise BadRequestError("output_dir must not be the batch root or contain it")
    params = req.params if req.op not in PARAMS else validate_params(PARAMS[req.op], req.params)
    if req.preset_id is not None:
        get_preset(db, user_id, req.preset_id)
    data = req.model_dump(mode="json") | {"root": str(root), "output_dir": str(out), "params": params}
    return start_job(db, worker, user_id=user_id, kind="batch", params=data, media_id=None, output_dir=out)

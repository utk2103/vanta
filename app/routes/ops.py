from __future__ import annotations

from fastapi import APIRouter

from app.routes import AUTH, Db, UserId, Worker, allowed_output_dir, start_job, validate_params
from app.schemas.jobs import JobOut
from app.schemas.operations import CompressParams, OpRequest, QualityRequest, ReframeParams
from app.services.jobs import get_media

router = APIRouter(prefix="/ops", tags=["ops"], dependencies=AUTH)


@router.post("/compress")
def compress(req: OpRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    params = validate_params(CompressParams, req.params)
    out = allowed_output_dir(req.output_dir)
    return start_job(db, worker, user_id=user_id, kind="compress", params=params, media_id=req.media_id, output_dir=out)


@router.post("/reframe")
def reframe(req: OpRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    params = validate_params(ReframeParams, req.params)
    out = allowed_output_dir(req.output_dir)
    return start_job(db, worker, user_id=user_id, kind="reframe", params=params, media_id=req.media_id, output_dir=out)


@router.post("/analyze")
def analyze(req: OpRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    out = allowed_output_dir(req.output_dir)
    return start_job(db, worker, user_id=user_id, kind="analyze", params={}, media_id=req.media_id, output_dir=out)


@router.post("/quality")
def quality(req: QualityRequest, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    get_media(db, user_id, req.reference_media_id)
    params = {"reference_media_id": req.reference_media_id}
    return start_job(db, worker, user_id=user_id, kind="quality", params=params, media_id=req.media_id, output_dir=None)

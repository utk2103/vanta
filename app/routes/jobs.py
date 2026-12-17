from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select

from app.db import session
from app.db.models import Job, utcnow
from app.exceptions import ConflictError, NotFoundError
from app.routes import AUTH, Db, UserId, Worker
from app.schemas.jobs import JobOut, JobStatus
from app.services.jobs import TERMINAL, get_job

router = APIRouter(prefix="/jobs", tags=["jobs"], dependencies=AUTH)

POLL_S = 0.5


@router.get("")
def list_jobs(
    user_id: UserId,
    db: Db,
    status: JobStatus | None = None,
    parent_id: int | None = None,
    input_media_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[JobOut]:
    q = select(Job).where(Job.user_id == user_id).order_by(Job.id.desc()).limit(limit)
    if status is not None:
        q = q.where(Job.status == status)
    if parent_id is not None:
        q = q.where(Job.parent_id == parent_id)
    if input_media_id is not None:
        q = q.where(Job.input_media_id == input_media_id)
    return [JobOut.model_validate(j) for j in db.scalars(q)]


@router.get("/{job_id}")
def read_job(job_id: int, user_id: UserId, db: Db) -> JobOut:
    return JobOut.model_validate(get_job(db, user_id, job_id))


def _snapshot(job_id: int, user_id: str) -> JobOut:
    with session.SessionLocal() as db:
        return JobOut.model_validate(get_job(db, user_id, job_id))


async def _events(job_id: int, user_id: str) -> AsyncIterator[str]:
    """Polls the DB (not the worker), so jobs run by the CLI stream too."""
    last = ""
    while True:
        job = await asyncio.to_thread(_snapshot, job_id, user_id)
        data = job.model_dump_json()
        if data != last:
            last = data
            yield f"data: {data}\n\n"
        if job.status in TERMINAL:
            return
        await asyncio.sleep(POLL_S)


@router.get("/{job_id}/events")
def job_events(job_id: int, user_id: UserId) -> StreamingResponse:
    _snapshot(job_id, user_id)  # 404 before the stream starts; no pooled connection held while streaming
    return StreamingResponse(
        _events(job_id, user_id), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


CANCEL_WAIT_S = 2.0


@router.post("/{job_id}/cancel")
def cancel_job(job_id: int, user_id: UserId, db: Db, worker: Worker) -> JobOut:
    job = get_job(db, user_id, job_id)
    if job.status in TERMINAL:
        raise ConflictError(f"Job {job_id} is already {job.status}")
    if worker.cancel(job_id):
        if job.kind == "batch":  # cascade: running children would otherwise keep the parent running for minutes
            children = db.scalars(select(Job.id).where(Job.parent_id == job_id, Job.status.not_in(TERMINAL)))
            for child_id in children:
                worker.cancel(child_id)
        # lean: bounded wait so the reply is the post-cancel row; a job slow to notice stays non-terminal here.
        deadline = time.monotonic() + CANCEL_WAIT_S
        while time.monotonic() < deadline:
            db.commit()  # end the read transaction so the worker's update is visible
            db.refresh(job)
            if job.status in TERMINAL:
                break
            time.sleep(0.05)
    elif job.status != "queued":
        raise ConflictError(f"Job {job_id} is running in another process ({job.origin})")
    else:
        job.status, job.finished_at = "cancelled", utcnow()  # never submitted here: nothing to stop
        db.commit()
    return JobOut.model_validate(job)


@router.get("/{job_id}/contact-sheet")
def contact_sheet(job_id: int, user_id: UserId, db: Db) -> FileResponse:
    result = get_job(db, user_id, job_id).result or {}
    candidates = [result.get("contact_sheet"), *(s.get("contact_sheet") for s in result.get("steps", []))]
    path = next((Path(c) for c in candidates if c), None)
    if path is None or not path.is_file():
        raise NotFoundError(f"Job {job_id} has no contact sheet")
    return FileResponse(path)

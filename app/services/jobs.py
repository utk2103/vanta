"""Job persistence around the pure media services. Shared by the server worker and the CLI."""

from __future__ import annotations

import importlib
import os
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.config import get_config
from app.db.models import Job, Media, utcnow
from app.exceptions import BadRequestError, FfmpegError, JobCancelled, NotFoundError
from app.logger import logger
from app.schemas.capture import CaptureParams
from app.schemas.operations import CompressParams, ReframeParams
from app.schemas.presets import PresetStep
from app.services.ffmpeg import ProgressCb
from app.services.probe import probe
from app.services.storage import default_output_dir

# kind -> "module:function", imported lazily so this module never depends on the media services at import time.
OPERATIONS: dict[str, str] = {
    "compress": "app.services.compress:compress",
    "reframe": "app.services.reframe:reframe",
    "analyze": "app.services.analyze:analyze",
    "quality": "app.services.quality:compare",
    "capture": "app.services.capture:capture",
    "fetch": "app.services.fetch:fetch",
    "preset": "app.services.jobs:run_preset",
    "batch": "app.services.batch:run_batch",
}
TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
OUTPUT_SOURCE = {"capture": "capture", "fetch": "fetch"}
PROGRESS_INTERVAL_S = 0.5


def create_job(
    db: Session,
    *,
    user_id: str,
    kind: str,
    params: dict[str, Any],
    input_media_id: int | None,
    output_dir: str | None,
    origin: Literal["server", "cli"],
    parent_id: int | None = None,
) -> Job:
    job = Job(
        user_id=user_id,
        kind=kind,
        params=params,
        input_media_id=input_media_id,
        output_dir=output_dir,
        origin=origin,
        parent_id=parent_id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def get_media(db: Session, user_id: str, media_id: int) -> Media:
    media = db.get(Media, media_id)
    if media is None or media.user_id != user_id:
        raise NotFoundError(f"Media {media_id} not found")
    return media


def get_job(db: Session, user_id: str, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None or job.user_id != user_id:
        raise NotFoundError(f"Job {job_id} not found")
    return job


def register_media(db: Session, *, user_id: str, path: Path, source: str) -> Media:
    """Idempotent on the resolved path. Probes new files (raises FfmpegError for non-media)."""
    p = path.resolve()
    existing = db.scalar(select(Media).where(Media.path == str(p)))
    if existing is not None:
        return existing
    info = probe(p)
    media = Media(
        user_id=user_id,
        path=str(p),
        source=source,
        size_bytes=info.size_bytes,
        duration_s=info.duration_s or None,
        width=info.video.width if info.video else None,
        height=info.video.height if info.video else None,
        probe=info.model_dump(mode="json"),
    )
    db.add(media)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # registered concurrently: return the winner
        return db.scalars(select(Media).where(Media.path == str(p))).one()
    db.refresh(media)
    return media


def _resolve(kind: str) -> Callable[..., Any]:
    if kind not in OPERATIONS:
        raise BadRequestError(f"Unknown job kind {kind!r}")
    module, _, name = OPERATIONS[kind].partition(":")
    fn: Callable[..., Any] = getattr(importlib.import_module(module), name)
    return fn


def _invoke(
    kind: str,
    src: Path | None,
    out_dir: Path | None,
    params: dict[str, Any],
    *,
    progress: ProgressCb,
    cancel: threading.Event | None,
    reference: Path | None = None,
) -> Any:
    """Adapts the per-kind service signatures to one call."""
    fn = _resolve(kind)
    kw: dict[str, Any] = {"progress": progress, "cancel": cancel}
    match kind:
        case "compress":
            return fn(src, out_dir, CompressParams.model_validate(params), **kw)
        case "reframe":
            return fn(src, out_dir, ReframeParams.model_validate(params), **kw)
        case "analyze":
            return fn(src, out_dir, **kw)
        case "quality":
            return fn(reference, src, **kw)
        case "capture":
            capture_params = {k: v for k, v in params.items() if k != "preset_id"}  # preset_id: chained, see _chain
            return fn(CaptureParams.model_validate(capture_params), out_dir, **kw)
        case "fetch":
            cfg = get_config()
            return fn(
                params["url"], out_dir, max_bytes=cfg.fetch_max_mb * 1_000_000, timeout_s=cfg.fetch_timeout_s, **kw
            )
        case "preset":
            return fn(src, out_dir, [PresetStep.model_validate(s) for s in params["steps"]], **kw)
    raise BadRequestError(f"Kind {kind!r} cannot run as a step")


def _as_result(value: Any) -> tuple[dict[str, Any], str | None]:
    """(result JSON, output media path) from a service return value."""
    if isinstance(value, Path):  # fetch
        return {"output": str(value)}, str(value)
    if isinstance(value, BaseModel):
        data = value.model_dump(mode="json")
        return data, data.get("output")
    data = dict(value)  # preset: {"steps": [...]} -> the last step's output
    steps = data.get("steps") or [{}]
    return data, steps[-1].get("output")


def _media_path(db: Session, media_id: int | None) -> Path | None:
    if media_id is None:
        return None
    media = db.get(Media, media_id)
    if media is None:
        raise NotFoundError(f"Media {media_id} not found")
    return Path(media.path)


def _chain_preset(db: Session, job: Job) -> int:
    """Ruling 18: a capture/fetch that carried a preset_id gets a preset job on its output media.
    Output dir defaults as for presets/{id}/run (Ruling 16)."""
    from app.services.presets import get_preset  # presets imports nothing from here, but keep jobs import-light

    preset = get_preset(db, job.user_id, job.params["preset_id"])
    media = db.get(Media, job.output_media_id)
    assert media is not None
    out = default_output_dir(Path(media.path), "preset", data_dir=get_config().data_dir)
    child = create_job(
        db,
        user_id=job.user_id,
        kind="preset",
        params={"preset_id": preset.id, "steps": preset.steps},
        input_media_id=media.id,
        output_dir=str(out),
        origin=job.origin,  # type: ignore[arg-type]  # Job.origin is a str column holding JobOrigin
    )
    return child.id


def execute_job(
    job_id: int,
    session_factory: Callable[[], Session],
    cancel: threading.Event | None = None,
    submit: Callable[[int], None] | None = None,
) -> None:
    """Runs one queued job to a terminal state. `submit` is passed to batch and used for a capture/fetch's chained
    preset job (None = run them inline: the CLI)."""
    with session_factory() as db:
        job = db.get(Job, job_id)
        if job is None:
            raise NotFoundError(f"Job {job_id} not found")
        if job.status != "queued":
            logger.warning("Job %s is %s, not queued; skipping", job_id, job.status)
            return
        job.status, job.pid, job.started_at = "running", os.getpid(), utcnow()
        db.commit()

        last_write = 0.0

        def progress(p: float) -> None:
            nonlocal last_write
            now = time.monotonic()
            if now - last_write >= PROGRESS_INTERVAL_S:
                last_write = now
                job.progress = p
                db.commit()

        try:
            if cancel is not None and cancel.is_set():
                raise JobCancelled("cancelled before start")
            kind, params = job.kind, job.params
            src, reference = _media_path(db, job.input_media_id), _media_path(db, params.get("reference_media_id"))
            out_dir = Path(job.output_dir) if job.output_dir else None
            db.commit()  # end the read transaction: no pooled connection is held while the op runs
            if kind == "batch":
                value = _resolve("batch")(job_id, session_factory, submit, cancel=cancel)
            else:
                value = _invoke(kind, src, out_dir, params, progress=progress, cancel=cancel, reference=reference)
            result, output = _as_result(value)
            job.result = result
            if output:
                source = OUTPUT_SOURCE.get(job.kind, "output")
                job.output_media_id = register_media(db, user_id=job.user_id, path=Path(output), source=source).id
            failed = result.get("failed") if job.kind == "batch" else 0
            if failed:
                job.status, job.error = "failed", f"{failed} of {result.get('total')} batch items failed"
            else:
                job.status = "succeeded"
            job.progress = 1.0
        except FfmpegError as exc:
            db.rollback()
            job.status, job.error, job.ffmpeg_argv, job.stderr_tail = "failed", str(exc), exc.argv, exc.stderr_tail
        except JobCancelled:
            db.rollback()
            job.status = "cancelled"
        except Exception as exc:
            logger.exception("Job %s (%s) failed", job_id, job.kind)
            db.rollback()
            job.status, job.error = "failed", repr(exc)
        job.finished_at = utcnow()
        db.commit()

        if job.status != "succeeded" or job.kind not in OUTPUT_SOURCE or not job.params.get("preset_id"):
            return
        try:
            chained = _chain_preset(db, job)
        except NotFoundError as exc:
            job.result = {**(job.result or {}), "preset_error": str(exc)}
            db.commit()
            return
        job.result = {**(job.result or {}), "preset_job_id": chained}
        db.commit()
    if submit is not None:
        submit(chained)
    else:
        execute_job(chained, session_factory, cancel)


def _scaled(progress: ProgressCb, i: int, n: int) -> ProgressCb:
    return lambda p: progress((i + p) / n)


def run_preset(
    src: Path, out_dir: Path, steps: list[PresetStep], *, progress: ProgressCb, cancel: threading.Event | None
) -> dict[str, Any]:
    """Chains steps: each step's output feeds the next. Intermediates go to data_dir/tmp/<uuid>/ (always removed);
    the last step, and analyze steps (their contact sheet is a deliverable), write to out_dir."""
    tmp = get_config().data_dir / "tmp" / uuid.uuid4().hex
    tmp.mkdir(parents=True)
    results: list[dict[str, Any]] = []
    current = src
    try:
        for i, step in enumerate(steps):
            last = i == len(steps) - 1
            step_out = out_dir if last or step.op == "analyze" else tmp
            value = _invoke(
                step.op, current, step_out, step.params, progress=_scaled(progress, i, len(steps)), cancel=cancel
            )
            data, output = _as_result(value)
            results.append(data)
            if output:
                current = Path(output)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # never mask the step's real exception
    return {"steps": results}


def _alive(pid: int | None) -> bool:
    if pid is None or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, owned by someone else
        return True
    return True


def recover_on_startup(db: Session) -> int:
    """Fails `running` jobs whose process is gone (or is us: we just started), server jobs still `queued`
    (their in-memory queue died with the old process), and queued CLI children whose parent has ended (no CLI will
    ever run them). Other queued CLI jobs are left: the CLI runs them inline."""
    running = [j for j in db.scalars(select(Job).where(Job.status == "running")) if not _alive(j.pid)]
    queued = list(db.scalars(select(Job).where(Job.status == "queued", Job.origin == "server")))
    stale = running + queued
    for job in stale:
        job.status, job.error, job.finished_at = "failed", "interrupted by restart", utcnow()
    db.flush()
    parent = aliased(Job)
    orphans = list(
        db.scalars(
            select(Job)
            .join(parent, Job.parent_id == parent.id)
            .where(Job.status == "queued", Job.origin == "cli", parent.status.in_(TERMINAL))
        )
    )
    for job in orphans:
        job.status, job.error, job.finished_at = "failed", "parent job ended", utcnow()
    db.commit()
    return len(stale) + len(orphans)

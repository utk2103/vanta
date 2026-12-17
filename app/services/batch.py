"""Batch jobs: one parent job fans out to one child job per matching input under a root folder."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_config
from app.db.models import Job, utcnow
from app.exceptions import FfmpegError, ForbiddenPathError, JobCancelled, NotFoundError
from app.schemas.operations import BatchFilter, BatchRequest, BatchSummary
from app.services.jobs import TERMINAL, create_job, execute_job, register_media
from app.services.presets import get_preset
from app.services.probe import probe
from app.services.storage import ASPECT_FOLDER, OP_FOLDER, resolve_allowed

POLL_S = 0.2
# Default output folders (Ruling 15): never inputs when directly under the batch root, whichever op made them.
OUTPUT_FOLDERS = frozenset({*OP_FOLDER.values(), *ASPECT_FOLDER.values()})
ASPECT_TOLERANCE = 0.02  # relative: 1080x1920 and 720x1280 are 9:16, 1080x1350 is not


def _has_aspect(path: Path, aspect: str) -> bool:
    try:
        video = probe(path).video
    except FfmpegError:
        return False
    if video is None or not video.height:
        return False
    w, h = (int(n) for n in aspect.split(":"))
    return abs(video.width / video.height - w / h) <= ASPECT_TOLERANCE * w / h


def _wanted(path: Path, flt: BatchFilter) -> bool:
    mb = path.stat().st_size / 1e6
    if (flt.min_mb is not None and mb < flt.min_mb) or (flt.max_mb is not None and mb > flt.max_mb):
        return False
    return flt.source_aspect is None or _has_aspect(path, flt.source_aspect)


def _dir_id(path: Path) -> tuple[int, int] | None:
    """(st_dev, st_ino): identity survives APFS case-folding and unicode normalisation; path strings do not."""
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_dev, st.st_ino


def is_within(path: Path, directory: Path) -> bool:
    """True if `path` is `directory` or under it, compared by filesystem identity."""
    target = _dir_id(directory)
    return target is not None and any(_dir_id(p) == target for p in (path, *path.parents))


def enumerate_inputs(root: Path, flt: BatchFilter, *, exclude: Path) -> tuple[list[Path], int]:
    """(matches, skipped). Never descends into `exclude` (the output dir) and ignores file symlinks into it, so
    outputs are never inputs. Default output folders directly under root (OUTPUT_FOLDERS) are skipped too, so
    another op's earlier outputs are not re-processed. Hidden files/dirs are ignored. `skipped` counts files with
    a wanted extension that fail the size/aspect filter, cannot be read (dangling symlinks, files gone mid-walk) or
    resolve outside the allowed roots (symlinks), plus one per output folder skipped by name (Ruling 19)."""
    roots = get_config().allowed_roots
    excluded = _dir_id(exclude)  # None: the output dir does not exist yet, so nothing in it to skip
    if excluded is not None and is_within(root, exclude):
        return [], 0
    exts = {"." + e.lower().lstrip(".") for e in flt.extensions}
    matches: list[Path] = []
    skipped = 0
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        at_root = here == root
        if flt.recursive and at_root:
            skipped += sum(d in OUTPUT_FOLDERS and _dir_id(here / d) != excluded for d in dirnames)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if flt.recursive
            and not d.startswith(".")
            and not (at_root and d in OUTPUT_FOLDERS)
            and _dir_id(here / d) != excluded
        )
        for name in sorted(filenames):
            path = here / name
            if name.startswith(".") or path.suffix.lower() not in exts:
                continue
            try:
                if excluded is not None and path.is_symlink() and is_within(path.resolve(), exclude):
                    continue
                resolve_allowed(path, roots)
                wanted = path.is_file() and _wanted(path, flt)
            except (OSError, ForbiddenPathError):
                wanted = False
            if wanted:
                matches.append(path)
            else:
                skipped += 1
    return matches, skipped


def run_batch(
    job_id: int,
    session_factory: Callable[[], Session],
    submit: Callable[[int], None] | None,
    cancel: threading.Event | None = None,
) -> BatchSummary:
    """Creates a child job per input (output_dir = out_root / rel.parent), submits them (server) or runs them
    inline (submit=None: the CLI), and waits for all to finish. On cancel it stops creating children, cancels the
    still-queued ones and raises JobCancelled. The parent's status is set by execute_job, not here."""
    is_cancelled = cancel.is_set if cancel is not None else lambda: False
    with session_factory() as db:
        parent = db.get(Job, job_id)
        if parent is None or parent.output_dir is None:
            raise NotFoundError(f"Batch job {job_id} not found or has no output_dir")
        req = BatchRequest.model_validate(parent.params)
        user_id, origin, out_root, root = parent.user_id, parent.origin, Path(parent.output_dir), Path(req.root)
        kind, params = req.op, req.params
        if req.op == "preset":
            assert req.preset_id is not None  # guaranteed by BatchRequest's validator
            params = {"preset_id": req.preset_id, "steps": get_preset(db, user_id, req.preset_id).steps}
        db.commit()  # no read transaction held while walking the tree

        inputs, skipped = enumerate_inputs(root, req.filter, exclude=out_root)
        sources: dict[int, Path] = {}
        failures: list[dict[str, Any]] = []
        for src in inputs:
            if is_cancelled():
                break
            try:
                media = register_media(db, user_id=user_id, path=src, source="path")
            except FfmpegError as exc:
                failures.append({"path": str(src), "job_id": None, "error": str(exc)})
                continue
            child = create_job(
                db,
                user_id=user_id,
                kind=kind,
                params=params,
                input_media_id=media.id,
                output_dir=str(out_root / src.relative_to(root).parent),
                origin=origin,  # type: ignore[arg-type]  # Job.origin is a str column holding JobOrigin
                parent_id=job_id,
            )
            sources[child.id] = src
            if submit is not None:
                submit(child.id)
            else:
                execute_job(child.id, session_factory, cancel)

        last_done = -1
        while True:
            if is_cancelled():
                # lean: racy against a child the worker is starting right now; that child just runs to the end.
                db.execute(
                    update(Job)
                    .where(Job.parent_id == job_id, Job.status == "queued")
                    .values(status="cancelled", finished_at=utcnow())
                )
            rows = db.execute(select(Job.id, Job.status, Job.error).where(Job.parent_id == job_id)).all()
            done = sum(r.status in TERMINAL for r in rows)
            if done != last_done:
                last_done = done
                db.execute(update(Job).where(Job.id == job_id).values(progress=done / max(len(rows), 1)))
            db.commit()
            if done == len(rows):
                break
            time.sleep(POLL_S)

    if is_cancelled():
        raise JobCancelled(f"batch {job_id} cancelled")
    for r in rows:
        if r.status != "succeeded":
            failures.append({"path": str(sources[r.id]), "job_id": r.id, "error": r.error or r.status})
    succeeded = sum(r.status == "succeeded" for r in rows)
    return BatchSummary(
        total=len(inputs), succeeded=succeeded, failed=len(failures), skipped=skipped, failures=failures
    )

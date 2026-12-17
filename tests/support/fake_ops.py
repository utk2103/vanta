"""Stand-ins for the media services, registered via monkeypatch on app.services.jobs.OPERATIONS."""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Job
from app.exceptions import FfmpegError, JobCancelled
from app.schemas.operations import BatchSummary, CompressParams, CompressResult
from app.services.ffmpeg import ProgressCb
from app.services.storage import output_path

TERMINAL = {"succeeded", "failed", "cancelled"}


def sleep_op(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    """Copies src to out_dir in five 'ticks', reporting progress and honouring cancel."""
    out = output_path(src, out_dir)
    try:
        for i in range(1, 6):
            if cancel is not None and cancel.wait(0.02):
                raise JobCancelled("cancelled")
            progress(i / 5)
        shutil.copyfile(src, out)
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return CompressResult(
        output=str(out), size_bytes=out.stat().st_size, attempts=1, video_kbps=None, met_target=True, argv=[]
    )


def ffmpeg_error_op(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    raise FfmpegError(["ffmpeg", "-i", str(src)], 1, "boom: invalid data")


def blocking_op(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    assert cancel is not None
    if cancel.wait(10):
        raise JobCancelled("cancelled")
    raise AssertionError("never cancelled")


def batch_op(
    job_id: int,
    session_factory: Callable[[], Session],
    submit: Callable[[int], None] | None,
    cancel: threading.Event | None = None,
) -> BatchSummary:
    """Creates one compress child, submits it, and waits for it: deadlocks if the parent holds the only slot."""
    from app.services.jobs import create_job

    with session_factory() as db:
        parent = db.get(Job, job_id)
        assert parent is not None and submit is not None
        child = create_job(
            db,
            user_id=parent.user_id,
            kind="compress",
            params={},
            input_media_id=parent.input_media_id,
            output_dir=parent.output_dir,
            origin="server",
            parent_id=job_id,
        )
        child_id = child.id
    submit(child_id)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with session_factory() as db:
            status = db.get(Job, child_id).status  # type: ignore[union-attr]
        if status in TERMINAL:
            ok = status == "succeeded"
            return BatchSummary(total=1, succeeded=int(ok), failed=int(not ok), skipped=0, failures=[])
        time.sleep(0.05)
    raise TimeoutError("child never finished")


def fake_fetch(
    url: str, out_dir: Path, *, max_bytes: int, timeout_s: float, progress: ProgressCb, cancel: threading.Event | None
) -> Path:
    """Writes a tiny real video instead of downloading `url`."""
    from tests.support.fixtures import make_video

    progress(1.0)
    return make_video(out_dir / "fetched.mp4", seconds=1, size="160x90", audio=False)


def fake_capture(params: Any, out_dir: Path, *, progress: ProgressCb, cancel: threading.Event | None) -> Any:
    from app.schemas.capture import CaptureResult
    from tests.support.fixtures import make_video

    out = make_video(out_dir / "capture.mp4", seconds=1, size="160x90", audio=False)
    return CaptureResult(output=str(out), frames=25, duration_s=1, width=160, height=90, screenshot=None)

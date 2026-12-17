from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.config import AppConfig
from app.db.models import Job, Media
from app.db.session import SessionLocal
from app.exceptions import ConflictError, FfmpegError
from app.schemas.presets import PresetIn, PresetStep
from app.services import jobs, presets
from app.services.worker import JobWorker
from tests.support.fixtures import make_video

TERMINAL = {"succeeded", "failed", "cancelled"}


@pytest.fixture
def media_id(settings: AppConfig, tmp_media_dir: Path) -> int:
    src = make_video(tmp_media_dir / "clip (1) ü.mp4", seconds=1, size="160x90")
    with SessionLocal() as db:
        return jobs.register_media(db, user_id="local", path=src, source="path").id


def _use(monkeypatch: pytest.MonkeyPatch, kind: str, fn: str) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, kind, f"tests.support.fake_ops:{fn}")


def _new_job(media_id: int, out_dir: Path, kind: str = "compress", params: dict | None = None) -> int:  # type: ignore[type-arg]
    with SessionLocal() as db:
        job = jobs.create_job(
            db,
            user_id="local",
            kind=kind,
            params=params or {},
            input_media_id=media_id,
            output_dir=str(out_dir),
            origin="server",
        )
        assert job.status == "queued"
        return job.id


def _job(job_id: int) -> Job:
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        assert job is not None
        db.expunge(job)
        return job


def test_register_media_is_idempotent(settings: AppConfig, media_id: int, tmp_media_dir: Path) -> None:
    with SessionLocal() as db:
        again = jobs.register_media(db, user_id="local", path=tmp_media_dir / "clip (1) ü.mp4", source="path")
        assert again.id == media_id
        assert (again.width, again.height, again.size_bytes > 0) == (160, 90, True)


def test_lifecycle_succeeds(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "sleep_op")
    job_id = _new_job(media_id, tmp_media_dir / "compressed")
    jobs.execute_job(job_id, SessionLocal)
    job = _job(job_id)
    assert job.status == "succeeded", job.error
    assert job.progress == 1
    assert job.pid == os.getpid()
    assert job.started_at is not None and job.finished_at is not None
    assert job.result is not None and job.result["output"].endswith("compressed/clip (1) ü.mp4")
    assert job.output_media_id is not None
    with SessionLocal() as db:
        out = db.get(Media, job.output_media_id)
        assert out is not None and out.source == "output" and out.path == job.result["output"]


def test_ffmpeg_error_stores_argv_and_stderr(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "ffmpeg_error_op")
    job_id = _new_job(media_id, tmp_media_dir / "compressed")
    jobs.execute_job(job_id, SessionLocal)
    job = _job(job_id)
    assert job.status == "failed"
    assert job.ffmpeg_argv is not None and job.ffmpeg_argv[0] == "ffmpeg"
    assert job.stderr_tail == "boom: invalid data"
    assert job.error and "exited with 1" in job.error


def test_unexpected_error_fails_with_repr(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "builtins:no_such_function")
    job_id = _new_job(media_id, tmp_media_dir / "compressed")
    jobs.execute_job(job_id, SessionLocal)
    job = _job(job_id)
    assert job.status == "failed" and job.error and "AttributeError" in job.error


def test_cancel_via_event(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "blocking_op")
    job_id = _new_job(media_id, tmp_media_dir / "compressed")
    cancel = threading.Event()
    t = threading.Thread(target=jobs.execute_job, args=(job_id, SessionLocal, cancel))
    t.start()
    time.sleep(0.2)
    assert _job(job_id).status == "running"
    cancel.set()
    t.join(5)
    assert _job(job_id).status == "cancelled"


def test_preset_runs_steps_and_cleans_tmp(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "sleep_op")
    steps = [{"op": "compress", "params": {}}, {"op": "compress", "params": {}}]
    job_id = _new_job(media_id, tmp_media_dir / "processed", kind="preset", params={"steps": steps})
    jobs.execute_job(job_id, SessionLocal)
    job = _job(job_id)
    assert job.status == "succeeded", job.error
    assert job.result is not None and len(job.result["steps"]) == 2
    assert job.result["steps"][-1]["output"].endswith("processed/clip (1) ü.mp4")
    assert job.output_media_id is not None
    assert list((settings.data_dir / "tmp").iterdir()) == []


def test_run_preset_cleans_tmp_on_failure(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "sleep_op")
    _use(monkeypatch, "reframe", "ffmpeg_error_op")
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="160x90")
    steps = [PresetStep(op="compress"), PresetStep(op="reframe")]
    with pytest.raises(FfmpegError):
        jobs.run_preset(src, tmp_media_dir / "out", steps, progress=lambda _: None, cancel=None)
    assert list((settings.data_dir / "tmp").iterdir()) == []


def test_recover_on_startup(settings: AppConfig) -> None:
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    with SessionLocal() as db:
        db.add_all(
            [
                Job(kind="compress", status="running", pid=dead.pid),
                Job(kind="compress", status="running", pid=os.getpid()),
                Job(kind="compress", status="running", pid=os.getppid(), origin="cli"),
                Job(kind="compress", status="queued"),
                Job(kind="compress", status="queued", origin="cli"),
            ]
        )
        db.commit()
        assert jobs.recover_on_startup(db) == 3
        rows = {j.id: (j.status, j.error) for j in db.query(Job).order_by(Job.id)}
    assert rows == {
        1: ("failed", "interrupted by restart"),
        2: ("failed", "interrupted by restart"),
        3: ("running", None),
        4: ("failed", "interrupted by restart"),
        5: ("queued", None),
    }


async def _wait_terminal(job_ids: list[int], timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(_job(j).status in TERMINAL for j in job_ids):
            return
        await asyncio.sleep(0.05)
    raise AssertionError([(j, _job(j).status) for j in job_ids])


async def test_worker_runs_jobs_sequentially(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "sleep_op")
    worker = JobWorker(max_concurrent=1)
    await worker.start()
    a, b = _new_job(media_id, tmp_media_dir / "c"), _new_job(media_id, tmp_media_dir / "c")
    worker.submit(a)
    worker.submit(b)
    await _wait_terminal([a, b])
    await worker.stop()
    ja, jb = _job(a), _job(b)
    assert (ja.status, jb.status) == ("succeeded", "succeeded")
    first, second = sorted([ja, jb], key=lambda j: j.started_at)  # type: ignore[arg-type,return-value]
    assert first.finished_at is not None and second.started_at is not None
    assert second.started_at >= first.finished_at


async def test_worker_cancel(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "blocking_op")
    worker = JobWorker(max_concurrent=1)
    await worker.start()
    job_id = _new_job(media_id, tmp_media_dir / "c")
    worker.submit(job_id)
    await asyncio.sleep(0.2)
    assert worker.cancel(job_id) is True
    await _wait_terminal([job_id])
    assert worker.cancel(999) is False
    await worker.stop()
    assert _job(job_id).status == "cancelled"


async def test_batch_parent_does_not_deadlock(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "sleep_op")
    _use(monkeypatch, "batch", "batch_op")
    worker = JobWorker(max_concurrent=1)
    await worker.start()
    parent = _new_job(media_id, tmp_media_dir / "c", kind="batch")
    worker.submit(parent)
    await _wait_terminal([parent])
    await worker.stop()
    job = _job(parent)
    assert job.status == "succeeded", job.error
    assert job.result is not None and job.result["succeeded"] == 1


def test_batch_with_failures_marks_parent_failed(
    settings: AppConfig, media_id: int, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "compress", "ffmpeg_error_op")
    _use(monkeypatch, "batch", "batch_op")
    parent = _new_job(media_id, tmp_media_dir / "c", kind="batch")
    jobs.execute_job(parent, SessionLocal, submit=lambda j: jobs.execute_job(j, SessionLocal))
    job = _job(parent)
    assert job.status == "failed" and job.result is not None and job.result["failed"] == 1


def test_presets_seeded_once_and_duplicates_conflict(settings: AppConfig) -> None:
    with SessionLocal() as db:
        assert presets.seed_defaults(db, "local") == 3
        assert presets.seed_defaults(db, "local") == 0
        names = {p.name: p.steps for p in presets.list_presets(db, "local")}
        assert names == {
            "under-20mb": [{"op": "compress", "params": {"mode": "target_size", "max_mb": 20}}],
            "ig-square": [
                {"op": "reframe", "params": {"aspect": "1:1", "mode": "smart"}},
                {"op": "compress", "params": {"mode": "target_size", "max_mb": 20}},
            ],
            "analyse": [{"op": "analyze", "params": {}}],
        }
        with pytest.raises(ConflictError):
            presets.create_preset(db, "local", PresetIn(name="analyse", steps=[PresetStep(op="analyze")]))
        created = presets.create_preset(db, "local", PresetIn(name="mine", steps=[PresetStep(op="analyze")]))
        presets.delete_preset(db, "local", created.id)
        assert len(presets.list_presets(db, "local")) == 3


def _preset_id() -> int:
    with SessionLocal() as db:
        p = presets.create_preset(db, "local", PresetIn(name="chain", steps=[PresetStep(op="compress", params={})]))
        return p.id


def test_fetch_with_preset_chains_inline_without_submit(settings: AppConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ruling 18, CLI path (submit=None): the preset job runs inline on the fetched media."""
    _use(monkeypatch, "fetch", "fake_fetch")
    _use(monkeypatch, "compress", "sleep_op")
    pid = _preset_id()
    out = settings.data_dir / "outputs"
    with SessionLocal() as db:
        fetch_id = jobs.create_job(
            db, user_id="local", kind="fetch", params={"url": "http://x/v.mp4", "preset_id": pid},
            input_media_id=None, output_dir=str(out), origin="cli",
        ).id  # fmt: skip
    jobs.execute_job(fetch_id, SessionLocal)
    fetched = _job(fetch_id)
    assert fetched.status == "succeeded", fetched.error
    chained = _job(fetched.result["preset_job_id"])
    assert chained.kind == "preset" and chained.status == "succeeded", chained.error
    assert chained.input_media_id == fetched.output_media_id and chained.origin == "cli"
    assert chained.params["preset_id"] == pid and Path(chained.output_dir or "") == out  # Ruling 16 default


def test_capture_with_preset_submits_chained_job(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Server path: the chained preset job is created queued and handed to `submit`."""
    _use(monkeypatch, "capture", "fake_capture")
    pid = _preset_id()
    out = tmp_media_dir / "caps"
    params = {"url": "http://x/", "duration_s": 1, "preset_id": pid}
    with SessionLocal() as db:
        cap_id = jobs.create_job(
            db, user_id="local", kind="capture", params=params, input_media_id=None, output_dir=str(out),
            origin="server",
        ).id  # fmt: skip
    submitted: list[int] = []
    jobs.execute_job(cap_id, SessionLocal, submit=submitted.append)
    cap = _job(cap_id)
    assert cap.status == "succeeded", cap.error
    chained = _job(cap.result["preset_job_id"])
    assert submitted == [chained.id] and chained.status == "queued"
    assert Path(chained.output_dir or "") == out / "processed"


def test_chain_with_deleted_preset_keeps_capture_succeeded(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, "capture", "fake_capture")
    with SessionLocal() as db:
        cap_id = jobs.create_job(
            db, user_id="local", kind="capture", params={"url": "http://x/", "preset_id": 999},
            input_media_id=None, output_dir=str(tmp_media_dir / "caps"), origin="server",
        ).id  # fmt: skip
    jobs.execute_job(cap_id, SessionLocal, submit=lambda _: None)
    cap = _job(cap_id)
    assert cap.status == "succeeded" and "999" in cap.result["preset_error"]


def test_recover_fails_cli_queued_children_of_ended_parents(settings: AppConfig) -> None:
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    with SessionLocal() as db:
        done = Job(kind="batch", status="failed", origin="cli")
        alive = Job(kind="batch", status="running", pid=os.getppid(), origin="cli")
        crashed = Job(kind="batch", status="running", pid=dead.pid, origin="cli")
        db.add_all([done, alive, crashed])
        db.flush()
        orphan = Job(kind="compress", status="queued", origin="cli", parent_id=done.id)
        waiting = Job(kind="compress", status="queued", origin="cli", parent_id=alive.id)
        stranded = Job(kind="compress", status="queued", origin="cli", parent_id=crashed.id)
        db.add_all([orphan, waiting, stranded])
        db.commit()
        assert jobs.recover_on_startup(db) == 3  # crashed parent + its child + the finished parent's child
        assert (orphan.status, waiting.status, stranded.status) == ("failed", "queued", "failed")
        assert orphan.error == "parent job ended" and orphan.finished_at is not None

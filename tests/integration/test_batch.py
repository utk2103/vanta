from __future__ import annotations

import shutil
import threading
import time
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppConfig, get_config
from app.db.models import Job, Media
from app.db.session import SessionLocal
from app.exceptions import FfmpegError
from app.main import create_app
from app.schemas.operations import BatchFilter, BatchRequest, CompressParams, CompressResult
from app.services import jobs
from app.services.batch import enumerate_inputs
from app.services.ffmpeg import ProgressCb
from tests.support.fake_ops import sleep_op
from tests.support.fixtures import make_video

TERMINAL = {"succeeded", "failed", "cancelled"}


def fail_on_c(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    if src.name == "c.mp4":
        raise FfmpegError(["ffmpeg", "-i", str(src)], 1, "boom")
    return sleep_op(src, out_dir, params, progress=progress, cancel=cancel)


@pytest.fixture
def tree(settings: AppConfig, tmp_media_dir: Path) -> tuple[Path, float]:
    """root/a.mp4 (big), root/b.mp4 (small), root/sub/c.mp4 (big), root/compressed/old.mp4 (big, a prior output)."""
    root = tmp_media_dir / "root"
    a = make_video(root / "a.mp4", seconds=2, size="640x360")
    b = make_video(root / "b.mp4", seconds=1, size="64x36", audio=False)
    (root / "sub").mkdir()
    (root / "compressed").mkdir()
    shutil.copyfile(a, root / "sub" / "c.mp4")
    shutil.copyfile(a, root / "compressed" / "old.mp4")
    assert b.stat().st_size < a.stat().st_size
    return root, (a.stat().st_size + b.stat().st_size) / 2 / 1e6


def _parent(root: Path, min_mb: float, *, origin: str = "cli") -> int:
    req = BatchRequest(root=str(root), filter=BatchFilter(min_mb=min_mb), op="compress", output_dir=str(root / "x"))
    with SessionLocal() as db:
        job = jobs.create_job(
            db,
            user_id="local",
            kind="batch",
            params=req.model_dump(mode="json"),
            input_media_id=None,
            output_dir=str(root / "compressed"),
            origin=origin,  # type: ignore[arg-type]
        )
        return job.id


def _children(parent: int) -> list[tuple[Job, str]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(Job, Media.path).join(Media, Job.input_media_id == Media.id).where(Job.parent_id == parent)
        )
        return [(j, p) for j, p in rows.all()]


def test_enumerate_skips_small_and_never_sees_outputs(tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    matches, skipped = enumerate_inputs(root, BatchFilter(min_mb=min_mb), exclude=root / "compressed")
    assert matches == [root / "a.mp4", root / "sub" / "c.mp4"]
    assert skipped == 1  # b.mp4; compressed/ is the excluded output dir, not a name-skip
    matches, _ = enumerate_inputs(root, BatchFilter(recursive=False), exclude=root / "compressed")
    assert matches == [root / "a.mp4", root / "b.mp4"]


def test_enumerate_skips_broken_and_output_symlinks(tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    (root / "gone.mp4").symlink_to(root / "nope.mp4")  # dangling: skipped, never aborts the walk
    (root / "link.mp4").symlink_to(root / "compressed" / "old.mp4")  # an earlier output: never an input
    matches, skipped = enumerate_inputs(root, BatchFilter(min_mb=min_mb), exclude=root / "compressed")
    assert matches == [root / "a.mp4", root / "sub" / "c.mp4"]
    assert skipped == 2


def test_enumerate_skips_symlink_escaping_allowed_roots(
    tree: tuple[Path, float], tmp_path_factory: pytest.TempPathFactory
) -> None:
    root, _ = tree
    secret = tmp_path_factory.mktemp("outside") / "secret.mp4"
    shutil.copyfile(root / "a.mp4", secret)
    (root / "escape.mp4").symlink_to(secret)
    matches, skipped = enumerate_inputs(root, BatchFilter(), exclude=root / "compressed")
    assert root / "escape.mp4" not in matches
    assert matches == [root / "a.mp4", root / "b.mp4", root / "sub" / "c.mp4"]
    assert skipped == 1


def test_enumerate_counts_name_skipped_output_folders(tree: tuple[Path, float]) -> None:
    """Ruling 19: a default output folder skipped by name at the root (Ruling 15) counts as one skip."""
    root, _ = tree
    (root / "square").mkdir()
    shutil.copyfile(root / "a.mp4", root / "square" / "a.mp4")
    matches, skipped = enumerate_inputs(root, BatchFilter(), exclude=root / "elsewhere")
    assert matches == [root / "a.mp4", root / "b.mp4", root / "sub" / "c.mp4"]
    assert skipped == 2  # compressed/ and square/


def test_enumerate_exclude_matched_by_identity_not_case(tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    if not (root / "COMPRESSED").exists():
        pytest.skip("case-sensitive filesystem")
    matches, _ = enumerate_inputs(root, BatchFilter(min_mb=min_mb), exclude=root / "COMPRESSED")
    assert matches == [root / "a.mp4", root / "sub" / "c.mp4"]


def test_enumerate_exclude_matched_by_identity_not_normalisation(tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    nfd, nfc = unicodedata.normalize("NFD", "vidéo out"), unicodedata.normalize("NFC", "vidéo out")
    (root / nfd).mkdir()
    shutil.copyfile(root / "a.mp4", root / nfd / "prior.mp4")
    if not (root / nfc).exists():
        pytest.skip("filesystem does not normalise unicode names")
    matches, _ = enumerate_inputs(root, BatchFilter(min_mb=min_mb), exclude=root / nfc)
    # compressed/ is a default output folder directly under root (Ruling 15), so it is skipped even when not excluded
    assert matches == [root / "a.mp4", root / "sub" / "c.mp4"]


def test_run_batch_unicode_names(settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:sleep_op")
    root = tmp_media_dir / "my clips (2) é"
    make_video(root / "sub dir (x) ñ" / "clip (1) ü.mp4", seconds=1, size="64x36", audio=False)
    parent = _parent(root, 0)
    jobs.execute_job(parent, SessionLocal)
    with SessionLocal() as db:
        job = db.get(Job, parent)
        assert job is not None and job.status == "succeeded", job and job.error
        assert job.progress == 1.0
    assert (root / "compressed" / "sub dir (x) ñ" / "clip (1) ü.mp4").stat().st_size > 0


def test_enumerate_output_dir_containing_root_yields_nothing(tree: tuple[Path, float]) -> None:
    root, _ = tree
    assert enumerate_inputs(root / "sub", BatchFilter(), exclude=root) == ([], 0)


def test_enumerate_source_aspect(settings: AppConfig, tmp_media_dir: Path) -> None:
    wide = make_video(tmp_media_dir / "wide.mp4", seconds=1, size="160x90", audio=False)
    tall = make_video(tmp_media_dir / "tall.mp4", seconds=1, size="90x160", audio=False)
    (tmp_media_dir / "notes.txt").write_text("not a video")
    matches, skipped = enumerate_inputs(tmp_media_dir, BatchFilter(source_aspect="9:16"), exclude=tmp_media_dir / "o")
    assert matches == [tall] and skipped == 1
    assert wide.exists()


def test_run_batch_inline_mirrors_subfolders(tree: tuple[Path, float], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:sleep_op")
    root, min_mb = tree
    parent = _parent(root, min_mb)
    jobs.execute_job(parent, SessionLocal)
    with SessionLocal() as db:
        job = db.get(Job, parent)
        assert job is not None and job.status == "succeeded", job and job.error
        assert job.result == {"total": 2, "succeeded": 2, "failed": 0, "skipped": 1, "failures": []}
    assert sorted(p for _, p in _children(parent)) == [str(root / "a.mp4"), str(root / "sub" / "c.mp4")]
    assert (root / "compressed" / "a.mp4").stat().st_size > 0
    assert (root / "compressed" / "sub" / "c.mp4").stat().st_size > 0
    assert sorted(p.name for p in (root / "compressed").iterdir()) == ["a.mp4", "old.mp4", "sub"]


def test_run_batch_one_failure_marks_parent_failed(tree: tuple[Path, float], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.integration.test_batch:fail_on_c")
    root, min_mb = tree
    parent = _parent(root, min_mb)
    jobs.execute_job(parent, SessionLocal)
    with SessionLocal() as db:
        job = db.get(Job, parent)
        assert job is not None and job.status == "failed" and job.result is not None
        assert (job.result["succeeded"], job.result["failed"]) == (1, 1)
        assert job.result["failures"][0]["path"] == str(root / "sub" / "c.mp4")
    assert {j.status for j, _ in _children(parent)} == {"succeeded", "failed"}
    assert (root / "compressed" / "a.mp4").exists()


def test_run_batch_stops_creating_children_once_cancelled(tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    parent = _parent(root, min_mb, origin="server")
    cancel = threading.Event()
    submitted: list[int] = []

    def submit(job_id: int) -> None:  # never runs the child: the batch must not wait on it forever
        submitted.append(job_id)
        cancel.set()

    jobs.execute_job(parent, SessionLocal, cancel=cancel, submit=submit)
    children = _children(parent)
    assert len(submitted) == 1 and [j.status for j, _ in children] == ["cancelled"]
    with SessionLocal() as db:
        assert db.get(Job, parent).status == "cancelled"  # type: ignore[union-attr]


@pytest.fixture
def client(settings: AppConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("VANTA_API_TOKEN", "tok")
    get_config.cache_clear()
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:sleep_op")
    with TestClient(create_app(), headers={"Authorization": "Bearer tok"}) as c:
        yield c


def _wait(client: TestClient, job_id: int) -> dict[str, Any]:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} never finished")


def test_batch_route(client: TestClient, tree: tuple[Path, float]) -> None:
    root, min_mb = tree
    body = {"root": str(root), "filter": {"min_mb": min_mb}, "op": "compress", "output_dir": str(root / "compressed")}
    res = client.post("/api/v1/batch", json=body)
    assert res.status_code == 200, res.text
    job = _wait(client, res.json()["id"])
    assert job["kind"] == "batch" and job["status"] == "succeeded", job
    assert job["result"]["total"] == 2
    children = client.get("/api/v1/jobs", params={"parent_id": job["id"]}).json()
    assert len(children) == 2 and {c["status"] for c in children} == {"succeeded"}
    assert (root / "compressed" / "sub" / "c.mp4").exists()


def test_batch_route_rejects_bad_paths_and_params(client: TestClient, tree: tuple[Path, float]) -> None:
    root, _ = tree
    out = str(root / "compressed")
    assert client.post("/api/v1/batch", json={"root": "/etc", "op": "analyze", "output_dir": out}).status_code == 403
    body = {"root": str(root / "sub"), "op": "analyze", "output_dir": str(root)}
    assert client.post("/api/v1/batch", json=body).status_code == 400
    body = {"root": str(root), "op": "analyze", "output_dir": str(root)}
    assert client.post("/api/v1/batch", json=body).status_code == 400
    body = {"root": str(root), "op": "analyze", "params": {"x": 1}, "output_dir": out}
    assert client.post("/api/v1/batch", json=body).status_code == 400
    body = {"root": str(root), "op": "compress", "params": {"crf": 99}, "output_dir": out}
    assert client.post("/api/v1/batch", json=body).status_code == 400
    body = {"root": str(root), "op": "preset", "preset_id": 9999, "output_dir": out}
    assert client.post("/api/v1/batch", json=body).status_code == 404


def test_batch_route_cancel_cascades_to_running_children(
    client: TestClient, tree: tuple[Path, float], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:blocking_op")
    root, min_mb = tree
    body = {"root": str(root), "filter": {"min_mb": min_mb}, "op": "compress", "output_dir": str(root / "compressed")}
    parent = client.post("/api/v1/batch", json=body).json()["id"]
    deadline = time.monotonic() + 10
    while not any(c["status"] == "running" for c in client.get("/api/v1/jobs", params={"parent_id": parent}).json()):
        assert time.monotonic() < deadline, "no child started"
        time.sleep(0.05)
    started = time.monotonic()
    assert client.post(f"/api/v1/jobs/{parent}/cancel").status_code == 200
    assert _wait(client, parent)["status"] == "cancelled"
    assert time.monotonic() - started < 5  # blocking_op would hold a child for 10 s without the cascade
    children = client.get("/api/v1/jobs", params={"parent_id": parent}).json()
    assert {c["status"] for c in children} == {"cancelled"}

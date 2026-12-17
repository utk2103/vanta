from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, get_config
from app.main import create_app
from app.services import jobs
from tests.support.fixtures import make_video

TERMINAL = {"succeeded", "failed", "cancelled"}


@pytest.fixture
def client(settings: AppConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("VANTA_API_TOKEN", "tok")
    get_config.cache_clear()
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:sleep_op")
    with TestClient(create_app(), headers={"Authorization": "Bearer tok"}) as c:
        yield c


@pytest.fixture
def media(client: TestClient, tmp_media_dir: Path) -> dict[str, Any]:
    src = make_video(tmp_media_dir / "gen-vids" / "a (1) ü.mp4", seconds=1, size="160x90")
    res = client.post("/api/v1/media/path", json={"path": str(src)})
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def _wait(client: TestClient, job_id: int) -> dict[str, Any]:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        job: dict[str, Any] = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in TERMINAL:
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} never finished")


def test_requires_token(client: TestClient) -> None:
    assert client.get("/api/v1/media", headers={"Authorization": ""}).status_code == 401
    res = client.get("/api/v1/media", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401 and res.json()["error"] == "UnauthorizedError"
    assert client.get("/api/v1/media").status_code == 200


def test_health_is_open_and_reports_capabilities(client: TestClient) -> None:
    res = client.get("/health", headers={"Authorization": ""})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok" and body["ffmpeg_version"]
    assert {"libx264", "libvmaf", "playwright", "opencv"} <= set(body["capabilities"])


def test_health_degraded_without_ffmpeg(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing() -> None:
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setattr("app.routes.health.capabilities", missing)
    body = client.get("/health").json()
    assert body["status"] == "degraded" and body["capabilities"] is None and "ffmpeg" in body["error"]


def test_register_path_outside_roots_is_403(client: TestClient) -> None:
    assert client.post("/api/v1/media/path", json={"path": "/etc/hosts"}).status_code == 403


def test_upload_returns_media(client: TestClient, settings: AppConfig, tmp_path: Path) -> None:
    src = make_video(tmp_path / "up.webm.mp4", seconds=1, size="160x90")
    with src.open("rb") as f:
        res = client.post("/api/v1/media", files={"file": ("../../evil name.mp4", f, "video/mp4")})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "upload" and (body["width"], body["height"]) == (160, 90)
    assert Path(body["path"]).parent == (settings.data_dir / "uploads").resolve()
    assert Path(body["path"]).name == "evil name.mp4"


def test_upload_rejects_non_media(client: TestClient, settings: AppConfig) -> None:
    res = client.post("/api/v1/media", files={"file": ("x.mp4", b"not a video", "video/mp4")})
    assert res.status_code == 400
    assert list((settings.data_dir / "uploads").iterdir()) == []


def test_media_list_get_file_range_and_thumb(client: TestClient, media: dict[str, Any]) -> None:
    assert [m["id"] for m in client.get("/api/v1/media").json()] == [media["id"]]
    assert client.get(f"/api/v1/media/{media['id']}").json() == media
    assert client.get("/api/v1/media/999").status_code == 404
    res = client.get(f"/api/v1/media/{media['id']}/file", headers={"Range": "bytes=0-99"})
    assert res.status_code == 206 and len(res.content) == 100
    thumb = client.get(f"/api/v1/media/{media['id']}/thumb")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"


def test_compress_output_dir_outside_roots_is_403(client: TestClient, media: dict[str, Any]) -> None:
    res = client.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": "/tmp/elsewhere"})
    assert res.status_code == 403


def test_compress_bad_params_is_400(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    res = client.post(
        "/api/v1/ops/compress",
        json={"media_id": media["id"], "output_dir": str(tmp_media_dir), "params": {"crf": 99}},
    )
    assert res.status_code == 400


def test_job_runs_to_success_and_streams_events(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    out_dir = tmp_media_dir / "gen-vids" / "compressed"
    res = client.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": str(out_dir)})
    assert res.status_code == 200, res.text
    job = res.json()
    assert job["kind"] == "compress" and job["params"]["mode"] == "target_size"

    with client.stream("GET", f"/api/v1/jobs/{job['id']}/events") as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[len("data: ") :]) for line in stream.iter_lines() if line.startswith("data: ")]
    assert events and events[-1]["status"] == "succeeded"

    done = _wait(client, job["id"])
    assert done["progress"] == 1 and done["output_media_id"] is not None
    assert Path(done["result"]["output"]).parent == out_dir
    assert [j["id"] for j in client.get("/api/v1/jobs").json()] == [job["id"]]


def test_default_output(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    res = client.get("/api/v1/fs/default-output", params={"media_id": media["id"], "op": "reframe", "aspect": "1:1"})
    assert res.status_code == 200
    assert res.json()["path"] == str((tmp_media_dir / "gen-vids" / "square").resolve())


def test_fs_list(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    res = client.get("/api/v1/fs/list", params={"path": str(tmp_media_dir)})
    assert res.json()["dirs"] == [str((tmp_media_dir / "gen-vids").resolve())]
    assert client.get("/api/v1/fs/list", params={"path": "/etc"}).status_code == 403


def test_presets_crud_and_run(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    assert {p["name"] for p in client.get("/api/v1/presets").json()} == {"under-20mb", "ig-square", "analyse"}
    body = {"name": "fast", "steps": [{"op": "compress", "params": {"mode": "crf"}}]}
    created = client.post("/api/v1/presets", json=body)
    assert created.status_code == 201
    assert client.post("/api/v1/presets", json=body).status_code == 409

    out_dir = str(tmp_media_dir / "processed")
    run = client.post(
        f"/api/v1/presets/{created.json()['id']}/run", json={"media_id": media["id"], "output_dir": out_dir}
    )
    assert run.status_code == 200, run.text
    assert run.json()["kind"] == "preset" and run.json()["params"]["preset_id"] == created.json()["id"]
    assert _wait(client, run.json()["id"])["status"] == "succeeded"

    missing = client.post("/api/v1/presets/999/run", json={"media_id": media["id"], "output_dir": out_dir})
    assert missing.status_code == 404
    assert client.delete(f"/api/v1/presets/{created.json()['id']}").status_code == 204
    assert client.delete(f"/api/v1/presets/{created.json()['id']}").status_code == 404


def test_cancel(
    client: TestClient, media: dict[str, Any], tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:blocking_op")
    job = client.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": str(tmp_media_dir)}).json()
    time.sleep(0.2)
    res = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert res.status_code == 200
    assert res.json()["status"] == "cancelled" and res.json()["finished_at"]  # post-cancel state, not the stale row
    assert _wait(client, job["id"])["status"] == "cancelled"
    assert client.post(f"/api/v1/jobs/{job['id']}/cancel").status_code == 409


def test_capture_without_playwright_is_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.routes.capture.find_spec", lambda _: None)
    res = client.post("/api/v1/capture", json={"params": {"url": "https://example.com"}})
    assert res.status_code == 503 and "playwright install" in res.json()["detail"]


def test_install_hint_is_one_constant() -> None:
    import app.routes.capture as route
    import app.services.capture as service
    import vanta.cli as cli

    assert route.INSTALL_HINT is service.INSTALL_HINT is cli.INSTALL_HINT


def test_list_jobs_filters(client: TestClient, media: dict[str, Any], tmp_media_dir: Path) -> None:
    body = {"media_id": media["id"], "output_dir": str(tmp_media_dir)}
    job = client.post("/api/v1/ops/compress", json=body).json()
    _wait(client, job["id"])
    assert [j["id"] for j in client.get("/api/v1/jobs", params={"input_media_id": media["id"]}).json()] == [job["id"]]
    assert client.get("/api/v1/jobs", params={"input_media_id": 999}).json() == []
    assert client.get("/api/v1/jobs", params={"parent_id": job["id"]}).json() == []
    assert len(client.get("/api/v1/jobs", params={"status": "succeeded"}).json()) == 1
    assert client.get("/api/v1/jobs", params={"status": "queued"}).json() == []


def test_fs_list_defaults_to_first_root(client: TestClient, settings: AppConfig) -> None:
    assert client.get("/api/v1/fs/list").json()["path"] == str(settings.allowed_roots[0].resolve())


def test_data_dir_outputs_allowed_when_outside_roots(
    settings: AppConfig, tmp_media_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ruling 10: DATA_DIR/outputs (the default for uploads) is an allowed output dir even outside allowed_roots."""
    monkeypatch.setenv("VANTA_API_TOKEN", "tok")
    monkeypatch.setenv("VANTA_ALLOWED_ROOTS", json.dumps([str(tmp_media_dir)]))
    get_config.cache_clear()
    assert not settings.data_dir.resolve().is_relative_to(tmp_media_dir.resolve())
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:sleep_op")
    src = make_video(tmp_path / "rec.mp4", seconds=1, size="160x90")
    with TestClient(create_app(), headers={"Authorization": "Bearer tok"}) as c:
        with src.open("rb") as f:
            media = c.post("/api/v1/media", files={"file": ("rec.mp4", f, "video/mp4")}).json()
        out = c.get("/api/v1/fs/default-output", params={"media_id": media["id"], "op": "compress"}).json()["path"]
        assert Path(out) == settings.data_dir / "outputs"
        job = c.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": out})
        assert job.status_code == 200, job.text
        assert _wait(c, job.json()["id"])["status"] == "succeeded"
        preset = next(p for p in c.get("/api/v1/presets").json() if p["name"] == "under-20mb")
        run = c.post(f"/api/v1/presets/{preset['id']}/run", json={"media_id": media["id"], "output_dir": out})
        assert run.status_code == 200, run.text
        assert _wait(c, run.json()["id"])["status"] == "succeeded"
        assert (
            c.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": str(tmp_path)}).status_code
            == 403
        )


def test_sse_does_not_hold_a_db_connection(
    client: TestClient, media: dict[str, Any], tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.db import session

    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.support.fake_ops:blocking_op")
    job = client.post("/api/v1/ops/compress", json={"media_id": media["id"], "output_dir": str(tmp_media_dir)}).json()
    time.sleep(0.2)
    with client.stream("GET", f"/api/v1/jobs/{job['id']}/events") as stream:
        lines = stream.iter_lines()
        assert next(lines).startswith("data: ")
        time.sleep(0.1)
        assert session.engine.pool.checkedout() == 0  # type: ignore[attr-defined]
        client.post(f"/api/v1/jobs/{job['id']}/cancel")
        assert any('"cancelled"' in line for line in lines)


def test_startup_migrates_an_empty_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.db import session

    db_file = tmp_path / "empty.db"
    db_file.touch()
    url = f"sqlite:///{db_file}"
    monkeypatch.setenv("VANTA_API_TOKEN", "tok")
    monkeypatch.setenv("VANTA_DATABASE_URL", url)
    monkeypatch.setenv("VANTA_DATA_DIR", str(tmp_path / "data"))
    get_config.cache_clear()
    engine = session.make_engine(url)
    old = session.engine
    monkeypatch.setattr(session, "engine", engine)
    session.SessionLocal.configure(bind=engine)
    try:
        with TestClient(create_app(), headers={"Authorization": "Bearer tok"}) as c:
            assert c.get("/health").status_code == 200
            assert len(c.get("/api/v1/presets").json()) == 3
    finally:
        session.SessionLocal.configure(bind=old)
        engine.dispose()
        get_config.cache_clear()


def test_thumb_of_unreadable_file_is_400(client: TestClient, media: dict[str, Any]) -> None:
    Path(media["path"]).write_bytes(b"not a video any more")
    assert client.get(f"/api/v1/media/{media['id']}/thumb").status_code == 400


def test_record_path_contract_upload_then_preset_with_null_output_dir(
    client: TestClient, settings: AppConfig, tmp_path: Path
) -> None:
    """Extension Record tab + preset (T11): multipart upload with source=tab-record, then presets/{id}/run with
    output_dir null -> server default (Ruling 16)."""
    src = make_video(tmp_path / "rec.mp4", seconds=1, size="160x90")
    with src.open("rb") as f:
        up = client.post(
            "/api/v1/media", files={"file": ("recording-1.webm", f, "video/webm")}, data={"source": "tab-record"}
        )
    assert up.status_code == 200, up.text
    assert up.json()["source"] == "tab-record"
    preset = next(p for p in client.get("/api/v1/presets").json() if p["name"] == "under-20mb")
    run = client.post(f"/api/v1/presets/{preset['id']}/run", json={"media_id": up.json()["id"], "output_dir": None})
    assert run.status_code == 200, run.text
    assert Path(run.json()["output_dir"]) == settings.data_dir / "outputs"


def test_preset_run_without_output_dir_defaults_next_to_input(
    client: TestClient, media: dict[str, Any], tmp_media_dir: Path
) -> None:
    preset = next(p for p in client.get("/api/v1/presets").json() if p["name"] == "under-20mb")
    run = client.post(f"/api/v1/presets/{preset['id']}/run", json={"media_id": media["id"]})
    assert run.status_code == 200, run.text
    assert Path(run.json()["output_dir"]) == tmp_media_dir / "gen-vids" / "processed"


@pytest.mark.parametrize("kind", ["fetch", "capture"])
def test_send_with_preset_chains_a_preset_job(
    client: TestClient, settings: AppConfig, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec §2.5 / Ruling 18: capture and fetch can carry a preset; it runs on their output."""
    monkeypatch.setitem(jobs.OPERATIONS, kind, f"tests.support.fake_ops:fake_{kind}")
    preset = next(p for p in client.get("/api/v1/presets").json() if p["name"] == "under-20mb")
    path, body = (
        ("/api/v1/media/fetch", {"url": "http://x/v.mp4"})
        if kind == "fetch"
        else ("/api/v1/capture", {"params": {"url": "http://x/", "duration_s": 1}})
    )
    assert client.post(path, json={**body, "preset_id": 999}).status_code == 404
    res = client.post(path, json={**body, "preset_id": preset["id"]})
    assert res.status_code == 200, res.text
    first = _wait(client, res.json()["id"])
    assert first["status"] == "succeeded", first["error"]
    chained = _wait(client, first["result"]["preset_job_id"])
    assert chained["kind"] == "preset" and chained["input_media_id"] == first["output_media_id"]
    assert chained["status"] == "succeeded", chained["error"]


def test_fs_list_can_browse_data_outputs(
    client: TestClient, settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ruling 10 makes DATA_DIR/outputs a valid output root, so the folder picker can browse it."""
    monkeypatch.setenv("VANTA_ALLOWED_ROOTS", json.dumps([str(tmp_media_dir)]))  # data_dir now outside the roots
    get_config.cache_clear()
    out = settings.data_dir / "outputs"
    (out / "sub").mkdir(parents=True)
    res = client.get("/api/v1/fs/list", params={"path": str(out)})
    assert res.status_code == 200, res.text
    assert res.json()["dirs"] == [str((out / "sub").resolve())]


@pytest.mark.parametrize(
    "step",
    [
        {"op": "compress", "params": {"crf": 99}},
        {"op": "compress", "params": {"bogus": 1}},
        {"op": "reframe", "params": {"aspect": "7:3"}},
        {"op": "analyze", "params": {"x": 1}},
    ],
)
def test_create_preset_validates_step_params(client: TestClient, step: dict[str, Any]) -> None:
    res = client.post("/api/v1/presets", json={"name": "bad", "steps": [step]})
    assert res.status_code == 400, res.text
    assert all(p["name"] != "bad" for p in client.get("/api/v1/presets").json())

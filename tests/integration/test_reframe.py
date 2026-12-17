from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path

import httpx
import pytest

from app.config import AppConfig
from app.exceptions import FfmpegError, JobCancelled
from app.schemas.operations import ReframeParams
from app.services.faces import MODEL_NAME, MODEL_URL, sample_faces
from app.services.probe import probe
from app.services.reframe import crop_expr, reframe
from tests.support.fixtures import make_video


@pytest.fixture(scope="session")
def yunet_cache(tmp_path_factory: pytest.TempPathFactory) -> Path | None:
    try:
        resp = httpx.get(MODEL_URL, follow_redirects=True, timeout=60)
        resp.raise_for_status()
    except httpx.HTTPError:
        return None
    path = tmp_path_factory.mktemp("models") / MODEL_NAME
    path.write_bytes(resp.content)
    return path


@pytest.fixture
def yunet(settings: AppConfig, yunet_cache: Path | None) -> bool:
    """Seed data_dir/models once per session so tests don't re-download the model."""
    if yunet_cache is None:
        return False
    (settings.data_dir / "models").mkdir(parents=True, exist_ok=True)
    shutil.copy(yunet_cache, settings.data_dir / "models" / MODEL_NAME)
    return True


def _dims(path: Path) -> tuple[int, int]:
    video = probe(path).video
    assert video is not None
    return video.width, video.height


def test_smart_square_keeps_audio(yunet: bool, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "ad (1).mp4", seconds=3, cuts=[1.5])
    out_dir = tmp_media_dir / "out"
    result = reframe(src, out_dir, ReframeParams(aspect="1:1", mode="smart"))
    out = Path(result.output)
    assert out.parent == out_dir
    assert _dims(out) == (720, 720) == (result.width, result.height)
    assert probe(out).audio is not None
    assert isinstance(result.faces_found, bool)
    assert result.faces_found is False
    assert result.cuts and len(result.offsets) == len(result.cuts) + 1  # piecewise crop expression ran
    assert all(o == 280 for o in result.offsets)


def test_pad_square(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "pad.mp4", seconds=1)
    result = reframe(src, tmp_media_dir / "out", ReframeParams(aspect="1:1", mode="pad"))
    assert _dims(Path(result.output)) == (1280, 1280)
    assert result.mode == "pad"


def test_center_on_rotated(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "phone.mp4", seconds=1, size="1280x720", rotate=90)
    result = reframe(src, tmp_media_dir / "out", ReframeParams(aspect="1:1", mode="center"))
    assert _dims(Path(result.output)) == (720, 720)
    assert result.offsets == [280]


def test_failure_deletes_reserved_output(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = tmp_media_dir / "broken.mp4"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"not a video")
    out_dir = tmp_media_dir / "out"
    with pytest.raises(FfmpegError):
        reframe(src, out_dir, ReframeParams(mode="center"))
    assert not list(out_dir.glob("*"))


def test_sample_faces_rotated_no_faces(yunet: bool, tmp_media_dir: Path) -> None:
    if not yunet:
        pytest.skip("YuNet model download unavailable")
    src = make_video(tmp_media_dir / "rot.mp4", seconds=1, size="1280x720", rotate=90, audio=False)
    assert sample_faces(src) == []


def test_cancel_deletes_reserved_output(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "c.mp4", seconds=1)
    out_dir = tmp_media_dir / "out"
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(JobCancelled):
        reframe(src, out_dir, ReframeParams(mode="center"), cancel=cancel)
    assert not list(out_dir.glob("*"))


def test_crop_expr_300_shots_runs_in_ffmpeg() -> None:
    cuts = [i / 300 for i in range(1, 300)]
    expr = crop_expr(cuts, [i % 280 * 2 for i in range(300)])
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25:duration=1",
         "-vf", f"crop=720:720:0:'{expr}'", "-f", "null", "-"],
        check=True,
    )  # fmt: skip


def test_reframe_reencodes_pcm_audio_from_mov(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = tmp_media_dir / "pcm.mov"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=1",
         "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "libx264", "-preset", "ultrafast",
         "-c:a", "pcm_s16le", str(src)],
        check=True,
    )  # fmt: skip
    res = reframe(src, tmp_media_dir / "out", ReframeParams(aspect="1:1", mode="center"))
    info = probe(Path(res.output))
    assert info.audio is not None and info.audio.codec == "aac"


def test_reframe_copies_aac_audio(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="640x360")
    with pytest.MonkeyPatch.context() as mp:
        seen: list[list[str]] = []
        import app.services.reframe as rf

        real = rf.run_ffmpeg
        mp.setattr(rf, "run_ffmpeg", lambda argv, **kw: seen.append(argv) or real(argv, **kw))
        reframe(src, tmp_media_dir / "out", ReframeParams(aspect="1:1", mode="center"))
    argv = seen[0]
    assert argv[argv.index("-c:a") + 1] == "copy"

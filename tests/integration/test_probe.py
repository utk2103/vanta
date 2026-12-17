from __future__ import annotations

from pathlib import Path

from app.services.probe import probe
from tests.support.fixtures import make_video


def test_probe_rotated_reports_display_dims(tmp_media_dir: Path) -> None:
    video = make_video(tmp_media_dir / "phone-1 (1).mp4", size="1280x720", rotate=90)
    result = probe(video)
    assert result.video is not None
    assert (result.video.width, result.video.height) == (720, 1280)
    assert result.video.rotation in (90, 270)
    assert result.video.fps == 25
    assert result.audio is not None and result.audio.channels == 1
    assert 3.9 < result.duration_s < 4.2
    assert result.size_bytes == video.stat().st_size


def test_probe_without_audio(tmp_media_dir: Path) -> None:
    result = probe(make_video(tmp_media_dir / "silent.mp4", audio=False, seconds=1))
    assert result.audio is None
    assert result.video is not None and (result.video.width, result.video.height) == (720, 1280)
    assert result.video.rotation == 0


def _piped_webm(path: Path, seconds: int = 3) -> Path:
    """Like a MediaRecorder tab recording: written through a pipe, so the webm has no Duration element."""
    import subprocess

    with path.open("wb") as f:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x240:rate=25:duration={seconds}",
             "-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:v", "libvpx", "-deadline", "realtime",
             "-c:a", "libopus", "-f", "webm", "pipe:1"],
            stdout=f, check=True,
        )  # fmt: skip
    return path


def test_probe_webm_without_duration_header_uses_last_packet(tmp_media_dir: Path) -> None:
    result = probe(_piped_webm(tmp_media_dir / "tab.webm"))
    assert 2.9 < result.duration_s < 3.1


def test_compress_target_size_on_piped_webm(tmp_media_dir: Path) -> None:
    from app.schemas.operations import CompressParams
    from app.services.compress import compress

    out = compress(_piped_webm(tmp_media_dir / "tab.webm"), tmp_media_dir / "out", CompressParams(max_mb=0.3))
    assert out.size_bytes < 300_000


def test_bitrate_with_unknown_duration_is_bad_request() -> None:
    import pytest

    from app.exceptions import BadRequestError
    from app.services.compress import video_bitrate_kbps

    with pytest.raises(BadRequestError, match="could not determine duration"):
        video_bitrate_kbps(20_000_000, 0.0, 128)

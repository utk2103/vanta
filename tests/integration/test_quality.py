from __future__ import annotations

from pathlib import Path

import pytest

from app.exceptions import BadRequestError, FfmpegError
from app.services import quality
from app.services.ffmpeg import FfmpegResult, capabilities
from app.services.quality import compare
from tests.support.fixtures import make_video


def test_quality_identical(tmp_media_dir: Path) -> None:
    video = make_video(tmp_media_dir / "q.mp4", seconds=2)
    r = compare(video, video)
    if capabilities().has_libvmaf:
        assert r.vmaf is not None and r.vmaf > 95
    else:
        assert r.ssim is not None and r.ssim > 0.99


def test_quality_aspect_mismatch(tmp_media_dir: Path) -> None:
    a = make_video(tmp_media_dir / "a.mp4", seconds=1, size="720x1280")
    b = make_video(tmp_media_dir / "b.mp4", seconds=1, size="720x720")
    with pytest.raises(BadRequestError):
        compare(a, b)


class _NoVmaf:
    has_libvmaf = False


def test_quality_ssim_psnr_fallback(tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(quality, "capabilities", lambda: _NoVmaf())
    video = make_video(tmp_media_dir / "q.mp4", seconds=2)
    r = compare(video, video)
    assert r.metric == "ssim_psnr" and r.vmaf is None
    assert r.ssim is not None and r.ssim > 0.99
    assert r.psnr == 100


@pytest.mark.parametrize("vmaf", [True, False])
def test_quality_parse_failure_raises(tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch, vmaf: bool) -> None:
    class _Caps:
        has_libvmaf = vmaf

    monkeypatch.setattr(quality, "capabilities", lambda: _Caps())
    monkeypatch.setattr(quality, "run_ffmpeg", lambda *a, **k: FfmpegResult(["ffmpeg"], 0, "junk", "junk"))
    video = make_video(tmp_media_dir / "q.mp4", seconds=1)
    with pytest.raises(FfmpegError):
        compare(video, video)

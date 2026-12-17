from __future__ import annotations

import threading

import pytest

from app.exceptions import FfmpegError, JobCancelled
from app.services.ffmpeg import capabilities, parse_out_time, run_ffmpeg


def test_parse_out_time() -> None:
    assert parse_out_time("out_time_us=1500000") == 1.5
    assert parse_out_time("out_time_us=N/A") is None
    assert parse_out_time("frame=10") is None


def test_run_ffmpeg_reports_progress() -> None:
    seen: list[float] = []
    res = run_ffmpeg(["-f", "lavfi", "-i", "nullsrc", "-t", "1", "-f", "null", "-"], duration_s=1, progress=seen.append)
    assert res.returncode == 0
    assert res.argv[:2] == ["ffmpeg", "-nostdin"]
    assert seen and seen[-1] >= 0.9
    assert all(0 <= p <= 1 for p in seen)


def test_run_ffmpeg_bad_argv_raises() -> None:
    with pytest.raises(FfmpegError) as info:
        run_ffmpeg(["-i", "/definitely/missing.mp4", "-f", "null", "-"])
    assert info.value.stderr_tail
    assert info.value.returncode != 0
    assert "/definitely/missing.mp4" in info.value.argv


def test_run_ffmpeg_preset_cancel() -> None:
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(JobCancelled):
        run_ffmpeg(["-f", "lavfi", "-i", "nullsrc", "-t", "1", "-f", "null", "-"], cancel=cancel)


def test_run_ffmpeg_cancel_terminates_running_process() -> None:
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    with pytest.raises(JobCancelled):
        run_ffmpeg(["-re", "-f", "lavfi", "-i", "testsrc2", "-t", "30", "-f", "null", "-"], cancel=cancel)


def test_capabilities() -> None:
    caps = capabilities()
    assert caps.ffmpeg_version
    assert "libx264" in caps.encoders
    assert "scale" in caps.filters
    assert caps.has_libvmaf == ("libvmaf" in caps.filters)

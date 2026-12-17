import pytest

from app.exceptions import BadRequestError
from app.schemas.operations import CompressParams
from app.services import compress as mod
from app.services.compress import compress
from app.services.probe import probe
from tests.support.fixtures import make_video


def test_impossible_target(tmp_path, monkeypatch):
    src = make_video(tmp_path / "a.mp4", seconds=4)
    called = []
    monkeypatch.setattr(mod, "run_ffmpeg", lambda *a, **k: called.append(1))
    with pytest.raises(BadRequestError):
        compress(src, tmp_path / "out", CompressParams(max_mb=0.05))
    assert not called
    assert not list((tmp_path / "out").glob("*"))


def test_target_size(tmp_path):
    src = make_video(tmp_path / "a.mp4", seconds=6, size="720x1280")
    r = compress(src, tmp_path / "out", CompressParams(max_mb=0.5))
    assert r.size_bytes < 500_000 and r.met_target
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["a.mp4"]


def test_no_audio(tmp_path):
    src = make_video(tmp_path / "a.mp4", seconds=2, audio=False)
    r = compress(src, tmp_path / "out", CompressParams())
    assert probe(tmp_path / "out" / "a.mp4").audio is None
    assert r.met_target


@pytest.mark.parametrize(
    "params",
    [
        CompressParams(mode="crf", crf=30, preset="ultrafast"),
        CompressParams(mode="bitrate", video_kbps=300, preset="ultrafast", audio="copy", codec="h265"),
    ],
)
def test_crf_and_bitrate_modes(tmp_path, params):
    src = make_video(tmp_path / "a.mp4", seconds=2)
    r = compress(src, tmp_path / "out", params)
    assert probe(r.output).video is not None


def test_retry_lowers_target(tmp_path, monkeypatch):
    src = make_video(tmp_path / "a.mp4", seconds=3)
    real = mod._size
    calls = []

    def fake(p):
        calls.append(1)
        return 10**9 if len(calls) == 1 else real(p)

    monkeypatch.setattr(mod, "_size", fake)
    r = compress(src, tmp_path / "out", CompressParams(max_mb=0.4, preset="ultrafast"))
    assert r.attempts == 2
    # first attempt's bitrate recoverable from math: 0.9x target
    first = mod.video_bitrate_kbps(int(0.4e6 * 0.95), 3.0, 128)
    second = mod.video_bitrate_kbps(int(int(0.4e6 * 0.95) * 0.9), 3.0, 128)
    assert abs(r.video_kbps - second) <= 2
    assert abs(r.video_kbps - 0.9 * first) <= 0.1 * first
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["a.mp4"]


def test_progress_ends_at_one(tmp_path):
    src = make_video(tmp_path / "a.mp4", seconds=3)
    seen = []
    compress(src, tmp_path / "out", CompressParams(max_mb=0.5, preset="ultrafast"), progress=seen.append)
    assert seen[-1] == 1.0 and all(0 <= v <= 1 for v in seen)


def test_target_size_h265(tmp_path):
    src = make_video(tmp_path / "a.mp4", seconds=3)
    r = compress(src, tmp_path / "out", CompressParams(max_mb=0.5, codec="h265", preset="ultrafast"))
    assert r.size_bytes < 500_000
    assert probe(r.output).video.codec == "hevc"


def test_target_size_audio_copy(tmp_path):
    src = make_video(tmp_path / "a.mp4", seconds=3)
    r = compress(src, tmp_path / "out", CompressParams(max_mb=0.5, audio="copy", preset="ultrafast"))
    assert r.size_bytes < 500_000
    assert probe(r.output).audio is not None

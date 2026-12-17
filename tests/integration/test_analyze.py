from __future__ import annotations

from pathlib import Path

from app.services.analyze import analyze
from tests.support.fixtures import make_video


def test_analyze_finds_planted_events(tmp_media_dir: Path) -> None:
    video = make_video(tmp_media_dir / "a (1).mp4", seconds=6, cuts=[2.0], black_at=(4.0, 4.6))
    out_dir = tmp_media_dir / "out"
    out_dir.mkdir()
    r = analyze(video, out_dir)
    assert len(r.scenes) >= 1 and any(abs(s - 2.0) <= 0.1 for s in r.scenes)
    assert any(s.start < 4.6 and s.end > 4.0 for s in r.black)
    assert len(r.bitrate_per_sec) in (6, 7)
    assert r.keyframe_times[0] == 0
    assert r.loudness is not None and r.loudness.integrated_lufs < 0
    assert Path(r.contact_sheet).is_file()
    assert Path(r.contact_sheet).parent == out_dir


def test_analyze_no_audio(tmp_media_dir: Path) -> None:
    video = make_video(tmp_media_dir / "mute.mp4", seconds=3, audio=False)
    r = analyze(video, tmp_media_dir)
    assert r.loudness is None and r.silence == []

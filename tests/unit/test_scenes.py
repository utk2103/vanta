from __future__ import annotations

from pathlib import Path

from app.services.scenes import scene_cuts
from tests.support.fixtures import make_video


def test_scene_cuts_finds_planted_cuts(tmp_media_dir: Path) -> None:
    video = make_video(tmp_media_dir / "cuts-1 (1).mp4", cuts=[1.5, 3.0])
    cuts = scene_cuts(video)
    assert len(cuts) == 2
    assert abs(cuts[0] - 1.5) <= 0.1
    assert abs(cuts[1] - 3.0) <= 0.1

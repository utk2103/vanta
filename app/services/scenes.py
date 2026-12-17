from __future__ import annotations

import re
import threading
from pathlib import Path

from app.services.ffmpeg import run_ffmpeg

_PTS_TIME = re.compile(r"pts_time:\s*(-?[\d.]+)")


def scene_cuts(path: Path, threshold: float = 0.3, *, cancel: threading.Event | None = None) -> list[float]:
    vf = f"select='gt(scene,{float(threshold)})',showinfo"
    res = run_ffmpeg(["-i", str(path), "-an", "-sn", "-vf", vf, "-f", "null", "-"], cancel=cancel)
    return [float(m) for m in _PTS_TIME.findall(res.stderr)]

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

# Visually distinct solid colours so each planted cut scores well above scene threshold 0.3.
CUT_COLOURS = ["white", "red", "blue", "lime", "magenta", "yellow"]


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def make_video(
    path: Path,
    *,
    seconds: float = 4,
    size: str = "720x1280",
    audio: bool = True,
    cuts: Sequence[float] = (),
    black_at: tuple[float, float] | None = None,
    rotate: int = 0,
    fps: int = 25,
) -> Path:
    """testsrc2 until the first cut, then a different solid colour after each cut.
    `black_at=(start, end)` replaces that span with black. `rotate` sets display rotation (stored dims unchanged)."""
    marks = {0.0, float(seconds), *cuts}
    if black_at:
        marks |= set(black_at)
    bounds = sorted(m for m in marks if 0 <= m <= seconds)

    inputs: list[str] = []
    for start, end in zip(bounds, bounds[1:], strict=False):
        if black_at and black_at[0] <= start < black_at[1]:
            src = "color=c=black:"
        else:
            shot = sum(1 for c in cuts if c <= start)
            src = "testsrc2=" if shot == 0 else f"color=c={CUT_COLOURS[(shot - 1) % len(CUT_COLOURS)]}:"
        inputs += ["-f", "lavfi", "-i", f"{src}size={size}:rate={fps}:duration={end - start}"]
    n = len(bounds) - 1
    graph = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    args = [*inputs]
    maps = ["-map", "[v]"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}"]
        maps += ["-map", f"{n}:a", "-c:a", "aac", "-b:a", "128k"]

    path.parent.mkdir(parents=True, exist_ok=True)
    target = path.with_name(f".tmp-{path.name}") if rotate else path
    _ffmpeg(
        *args,
        "-filter_complex",
        graph,
        *maps,
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        str(target),
    )
    if rotate:
        _ffmpeg("-display_rotation", str(rotate), "-i", str(target), "-c", "copy", str(path))
        target.unlink()
    return path

from __future__ import annotations

import re
import threading
from pathlib import Path

from app.schemas.operations import AnalysisResult, Loudness, Segment
from app.services.ffmpeg import ProgressCb, ffprobe_json, run_ffmpeg
from app.services.probe import probe
from app.services.scenes import scene_cuts
from app.services.storage import unique_path

_NUM = r"(-?[\d.]+)"


def _segments(stderr: str, name: str, duration: float) -> list[Segment]:
    """Pair `<name>_start`/`<name>_end` events; an unterminated start runs to the end of the file."""
    out: list[Segment] = []
    start: float | None = None
    for m in re.finditer(rf"{name}_(start|end):\s*{_NUM}", stderr):
        if m[1] == "start":
            start = float(m[2])
        elif start is not None:
            out.append(Segment(start=start, end=float(m[2])))
            start = None
    if start is not None:
        out.append(Segment(start=start, end=duration))
    return out


def _loudness(stderr: str) -> Loudness | None:
    i = re.findall(rf"Integrated loudness:\s+I:\s+{_NUM} LUFS", stderr)
    lra = re.findall(rf"Loudness range:\s+LRA:\s+{_NUM} LU", stderr)
    peak = re.findall(rf"True peak:\s+Peak:\s+{_NUM} dBFS", stderr)
    if not (i and lra and peak):
        return None
    return Loudness(integrated_lufs=float(i[-1]), lra=float(lra[-1]), true_peak_dbtp=float(peak[-1]))


def _packets(src: Path) -> tuple[list[float], list[float]]:
    data = ffprobe_json(src, "-show_packets", "-select_streams", "v:0", "-show_entries", "packet=pts_time,size,flags")
    buckets: dict[int, int] = {}
    keyframes: list[float] = []
    for p in data.get("packets", []):
        if "pts_time" not in p:
            continue
        t = float(p["pts_time"])
        buckets[int(t)] = buckets.get(int(t), 0) + int(p["size"])
        if "K" in p.get("flags", ""):
            keyframes.append(t)
    kbps = [buckets.get(s, 0) * 8 / 1000 for s in range(max(buckets, default=-1) + 1)]
    return kbps, sorted(keyframes)


def analyze(
    src: Path,
    out_dir: Path,
    *,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> AnalysisResult:
    info = probe(src)
    kbps, keyframes = _packets(src)
    args = ["-i", str(src), "-vf", "blackdetect=d=0.2:pix_th=0.10,freezedetect=n=-60dB:d=1"]
    if info.audio:
        args += ["-af", "silencedetect=n=-50dB:d=0.5,ebur128=peak=true"]
    res = run_ffmpeg([*args, "-f", "null", "-"], duration_s=info.duration_s, progress=progress, cancel=cancel)
    scenes = scene_cuts(src, cancel=cancel)

    out_dir.mkdir(parents=True, exist_ok=True)
    sheet = unique_path(out_dir, f"{src.stem}-contact.jpg")
    try:
        vf = f"fps=20/{max(info.duration_s, 1.0)},scale=320:-2,tile=5x4"
        run_ffmpeg(["-i", str(src), "-an", "-vf", vf, "-frames:v", "1", "-update", "1", str(sheet)], cancel=cancel)
    except BaseException:
        sheet.unlink(missing_ok=True)
        raise

    return AnalysisResult(
        probe=info,
        scenes=scenes,
        bitrate_per_sec=kbps,
        keyframe_times=keyframes,
        black=_segments(res.stderr, "black", info.duration_s),
        freeze=_segments(res.stderr, "freeze", info.duration_s),
        silence=_segments(res.stderr, "silence", info.duration_s) if info.audio else [],
        loudness=_loudness(res.stderr) if info.audio else None,
        contact_sheet=str(sheet),
    )

from __future__ import annotations

import bisect
import statistics
import threading
from pathlib import Path
from typing import Literal

from app.exceptions import BadRequestError
from app.schemas.operations import ReframeParams, ReframeResult
from app.services.faces import FaceSample, sample_faces
from app.services.ffmpeg import ProgressCb, run_ffmpeg
from app.services.probe import probe
from app.services.scenes import scene_cuts
from app.services.storage import output_path

Axis = Literal["x", "y"]
EYE_LINE = 0.40  # eye line sits 40% down the crop when cropping vertically
CHAIN_MAX_SHOTS = 32  # ffmpeg's expression parser fails on ~100-deep nesting; balance the tree past this


def _even(v: float) -> int:
    return int(v) // 2 * 2


def _ratio(aspect: str) -> tuple[int, int]:
    a, b = aspect.split(":")
    return int(a), int(b)


def crop_box(width: int, height: int, aspect: str) -> tuple[int, int, Axis]:
    a, b = _ratio(aspect)
    if width * b > height * a:
        return _even(height * a // b), _even(height), "x"
    return _even(width), _even(width * b // a), "y"


def shot_offsets(
    cuts: list[float],
    faces: list[FaceSample],
    *,
    crop_w: int,
    crop_h: int,
    src_w: int,
    src_h: int,
    axis: Axis,
) -> list[int]:
    if axis == "y":
        hi = src_h - crop_h
        wanted = [(f.t, f.eye_y - EYE_LINE * crop_h) for f in faces]
    else:
        hi = src_w - crop_w
        wanted = [(f.t, f.eye_x - 0.5 * crop_w) for f in faces]
    per_shot: list[list[float]] = [[] for _ in range(len(cuts) + 1)]
    for t, off in wanted:
        per_shot[bisect.bisect_right(cuts, t)].append(min(max(off, 0), hi))
    everything = [o for shot in per_shot for o in shot]
    fallback = statistics.median(everything) if everything else hi // 2
    return [_even(statistics.median(shot) if shot else fallback) for shot in per_shot]


def crop_expr(cuts: list[float], offsets: list[int]) -> str:
    # Merge adjacent shots that share an offset: shot i starts at merged_cuts[i-1].
    merged_cuts: list[float] = []
    merged: list[int] = [offsets[0]]
    for cut, off in zip(cuts, offsets[1:], strict=True):
        if off != merged[-1]:
            merged_cuts.append(cut)
            merged.append(off)
    if len(merged) > CHAIN_MAX_SHOTS:
        return _tree(merged_cuts, merged, 0, len(merged) - 1)
    expr = str(merged[-1])
    for cut, off in zip(reversed(merged_cuts), reversed(merged[:-1]), strict=True):
        expr = f"if(lt(t,{cut}),{off},{expr})"
    return expr


def _tree(cuts: list[float], offsets: list[int], lo: int, hi: int) -> str:
    if lo == hi:
        return str(offsets[lo])
    mid = (lo + hi + 1) // 2
    return f"if(lt(t,{cuts[mid - 1]}),{_tree(cuts, offsets, lo, mid - 1)},{_tree(cuts, offsets, mid, hi)})"


MP4_AUDIO = {"aac", "mp3", "opus", "alac"}


def reframe(
    src: Path,
    out_dir: Path,
    params: ReframeParams,
    *,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> ReframeResult:
    out = output_path(src, out_dir)
    try:
        info = probe(src)
        if info.video is None:
            raise BadRequestError(f"No video stream: {src}")
        src_w, src_h = info.video.width, info.video.height
        mode = params.mode
        cuts: list[float] = []
        offsets: list[int] = []
        faces: list[FaceSample] | None = []
        if mode == "pad":
            a, b = _ratio(params.aspect)
            long_side = _even(max(src_w, src_h))
            w, h = (long_side, _even(long_side * b // a)) if a >= b else (_even(long_side * a // b), long_side)
            vf = (
                f"split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:2[bg];"
                f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2"
            )
        else:
            w, h, axis = crop_box(src_w, src_h, params.aspect)
            if mode == "smart":
                faces = sample_faces(src, cancel=cancel)
                if faces is None:
                    mode = "center"
                else:
                    cuts = scene_cuts(src, params.scene_threshold, cancel=cancel)
            offsets = shot_offsets(cuts, faces or [], crop_w=w, crop_h=h, src_w=src_w, src_h=src_h, axis=axis)
            expr = f"'{crop_expr(cuts, offsets)}'"
            x, y = (expr, "0") if axis == "x" else ("0", expr)
            vf = f"crop={w}:{h}:{x}:{y}"
        # PCM/Vorbis etc. are not (portably) valid in mp4: older ffmpeg refuses them, newer muxes unplayable files.
        audio = (
            ["-c:a", "copy"] if info.audio is None or info.audio.codec in MP4_AUDIO else ["-c:a", "aac", "-b:a", "192k"]
        )
        run_ffmpeg(
            [
                "-i", str(src), "-vf", vf,
                "-c:v", "libx264", "-crf", str(params.crf), "-preset", "slow",
                *audio, "-movflags", "+faststart", str(out),
            ],
            duration_s=info.duration_s,
            progress=progress,
            cancel=cancel,
        )  # fmt: skip
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    return ReframeResult(
        output=str(out), width=w, height=h, mode=mode, cuts=cuts, offsets=offsets, faces_found=bool(faces)
    )

from __future__ import annotations

import tempfile
import threading
from pathlib import Path

from app.exceptions import BadRequestError
from app.schemas.operations import CompressParams, CompressResult
from app.services.ffmpeg import ProgressCb, run_ffmpeg
from app.services.probe import probe
from app.services.storage import output_path

MAX_ATTEMPTS = 3


def video_bitrate_kbps(target_bytes: int, duration_s: float, audio_kbps: int) -> int:
    if duration_s <= 0:
        raise BadRequestError("could not determine duration")
    kbps = int(target_bytes * 8 / duration_s / 1000) - audio_kbps
    if kbps < 100:
        raise BadRequestError("target too small for duration")
    return kbps


def _size(path: Path) -> int:
    return path.stat().st_size


def compress(
    src: Path,
    out_dir: Path,
    params: CompressParams,
    *,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> CompressResult:
    info = probe(src)
    has_audio = info.audio is not None and params.audio != "none"
    if params.audio == "copy" and info.audio and info.audio.bit_rate:
        audio_kbps = info.audio.bit_rate // 1000
    else:
        audio_kbps = params.audio_kbps if has_audio else 0
    lib, tag = ("libx264", []) if params.codec == "h264" else ("libx265", ["-tag:v", "hvc1"])
    audio_args = ["-an"]
    if has_audio:
        audio_args = ["-c:a", "copy"] if params.audio == "copy" else ["-c:a", "aac", "-b:a", f"{params.audio_kbps}k"]
    base = ["-i", str(src), "-c:v", lib, "-preset", params.preset, *tag]
    two_pass = params.mode == "target_size"

    attempt = 1

    def report(done: float) -> None:
        if progress:
            progress(min(done / (2 * attempt if two_pass else 1), 1.0))

    def finish(result: CompressResult) -> CompressResult:
        if progress:
            progress(1.0)
        return result

    out = output_path(src, out_dir)
    try:
        if not two_pass:
            rate = ["-crf", str(params.crf)] if params.mode == "crf" else ["-b:v", f"{params.video_kbps}k"]
            argv = [*base, *rate, *audio_args, "-movflags", "+faststart", str(out)]
            res = run_ffmpeg(argv, duration_s=info.duration_s, progress=report, cancel=cancel)
            return finish(CompressResult(
                output=str(out), size_bytes=_size(out), attempts=1,
                video_kbps=params.video_kbps if params.mode == "bitrate" else None,
                met_target=True, argv=res.argv,
            ))

        assert params.max_mb is not None  # guaranteed by CompressParams validator
        target = int(params.max_mb * 1e6 * 0.95)
        last: CompressResult | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                kbps = video_bitrate_kbps(target, info.duration_s, audio_kbps)
            except BadRequestError:
                if last is None:
                    raise
                return finish(last.model_copy(update={"met_target": False}))
            with tempfile.TemporaryDirectory() as tmp:
                log = str(Path(tmp) / "pass")
                for n in (1, 2):
                    tail = ["-an", "-f", "null", "-"] if n == 1 else [*audio_args, "-movflags", "+faststart", str(out)]
                    pass_args = (
                        ["-pass", str(n), "-passlogfile", log]
                        if params.codec == "h264"
                        else ["-x265-params", f"pass={n}:stats={log}.log"]
                    )
                    argv = [*base, "-b:v", f"{kbps}k", *pass_args, *tail]
                    base_done = (attempt - 1) * 2 + (n - 1)

                    def on_progress(f: float, b: int = base_done) -> None:
                        report(b + f)

                    res = run_ffmpeg(argv, duration_s=info.duration_s, cancel=cancel, progress=on_progress)
            size = _size(out)
            met = size < params.max_mb * 1e6
            last = CompressResult(
                output=str(out), size_bytes=size, attempts=attempt,
                video_kbps=kbps, met_target=met, argv=res.argv,
            )
            if met or attempt == MAX_ATTEMPTS:
                return finish(last)
            target = int(target * 0.9)
        raise AssertionError("unreachable")
    except BaseException:
        out.unlink(missing_ok=True)
        raise

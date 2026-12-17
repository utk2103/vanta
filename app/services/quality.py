from __future__ import annotations

import re
import threading
from pathlib import Path

from app.exceptions import BadRequestError, FfmpegError
from app.schemas.operations import QualityResult
from app.services.ffmpeg import ProgressCb, capabilities, run_ffmpeg
from app.services.probe import probe


def compare(
    reference: Path,
    distorted: Path,
    *,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> QualityResult:
    ref, dist = probe(reference), probe(distorted)
    if ref.video is None or dist.video is None:
        raise BadRequestError("both files need a video stream")
    w, h = ref.video.width, ref.video.height
    if abs((dist.video.width / dist.video.height) / (w / h) - 1) > 0.01:
        raise BadRequestError("aspect ratios differ by more than 1%")
    scaled = f"[1:v]scale={w}:{h}:flags=bicubic"
    inputs = ["-i", str(reference), "-i", str(distorted)]
    tail = ["-f", "null", "-"]

    if capabilities().has_libvmaf:
        graph = f"{scaled}[d];[d][0:v]libvmaf"
        res = run_ffmpeg([*inputs, "-lavfi", graph, *tail], duration_s=ref.duration_s, progress=progress, cancel=cancel)
        m = re.search(r"VMAF score:\s*([\d.]+)", res.stderr)
        if not m:
            raise FfmpegError(res.argv, res.returncode, "no VMAF score in output: " + res.stderr_tail)
        return QualityResult(metric="vmaf", vmaf=float(m[1]), ssim=None, psnr=None)

    graph = f"[0:v]split[r1][r2];{scaled}[d];[d][r1]ssim[o];[o][r2]psnr"
    res = run_ffmpeg([*inputs, "-lavfi", graph, *tail], duration_s=ref.duration_s, progress=progress, cancel=cancel)
    ssim = re.search(r"SSIM .*?All:([\d.]+)", res.stderr)
    psnr = re.search(r"PSNR .*?average:([\d.]+|inf)", res.stderr)
    if not (ssim and psnr):
        raise FfmpegError(res.argv, res.returncode, "no SSIM/PSNR in output: " + res.stderr_tail)
    # lean: identical inputs give psnr=inf, which JSON can't carry; cap at 100 dB
    return QualityResult(metric="ssim_psnr", vmaf=None, ssim=float(ssim[1]), psnr=min(float(psnr[1]), 100.0))

from __future__ import annotations

import base64
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, cast

from app.config import get_config
from app.exceptions import CapabilityUnavailableError, FfmpegError, JobCancelled
from app.schemas.capture import CaptureParams, CaptureResult
from app.services.ffmpeg import ProgressCb
from app.services.storage import unique_path

INSTALL_HINT = "playwright not installed: uv pip install -e '.[capture]' && uv run playwright install chromium"
SCROLL_JS = "f => window.scrollTo(0, f * (document.documentElement.scrollHeight - window.innerHeight))"


def open_ffmpeg_stdin(args: list[str]) -> subprocess.Popen[bytes]:
    argv = [get_config().ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y", *args]
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def capture(
    params: CaptureParams,
    out_dir: Path,
    *,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> CaptureResult:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise CapabilityUnavailableError(INSTALL_HINT) from exc

    w, h, fps = params.width, params.height, params.fps
    total = round(fps * params.duration_s)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = unique_path(out_dir, f"capture-{params.url.host}.mp4")
    shot = unique_path(out_dir, f"{out.stem}.png") if params.full_page_screenshot else None
    proc: subprocess.Popen[bytes] | None = None
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except PlaywrightError as exc:
                raise CapabilityUnavailableError(INSTALL_HINT) from exc
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=params.device_scale_factor)
            networkidle = params.wait_for == "networkidle"
            page.goto(str(params.url), wait_until="networkidle" if networkidle else "load")
            if not networkidle:
                page.wait_for_selector(params.wait_for)
            if shot is not None:
                page.screenshot(path=shot, full_page=True)

            latest = page.screenshot(type="jpeg", quality=90)  # in case the screencast is slow to deliver

            def on_frame(event: dict[str, Any]) -> None:
                nonlocal latest
                latest = base64.b64decode(event["data"])
                cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

            cdp = page.context.new_cdp_session(page)
            cdp.on("Page.screencastFrame", on_frame)
            scale = params.device_scale_factor
            cdp.send(
                "Page.startScreencast",
                {"format": "jpeg", "quality": 90, "maxWidth": int(w * scale), "maxHeight": int(h * scale)},
            )
            # fmt: off
            proc = open_ffmpeg_stdin([
                "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
                "-vf", f"scale={w}:{h},format=yuv420p",
                "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-movflags", "+faststart", str(out),
            ])
            # fmt: on
            assert proc.stdin is not None
            start = time.monotonic()
            for i in range(total):
                if cancel is not None and cancel.is_set():
                    raise JobCancelled("cancelled")
                # Sync Playwright only dispatches CDP events while we are inside one of its calls.
                page.wait_for_timeout(max(0.0, start + i / fps - time.monotonic()) * 1000)
                if params.scroll == "smooth":
                    page.evaluate(SCROLL_JS, i / max(1, total - 1))
                try:
                    proc.stdin.write(latest)
                except BrokenPipeError:
                    break  # ffmpeg died; its exit code and stderr are reported below
                if progress is not None:
                    progress((i + 1) / total)
            cdp.send("Page.stopScreencast")
            browser.close()
        _, stderr = proc.communicate()
        if proc.returncode != 0:
            raise FfmpegError(cast(list[str], proc.args), proc.returncode, stderr.decode(errors="replace"))
    except BaseException:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        out.unlink(missing_ok=True)
        if shot is not None:
            shot.unlink(missing_ok=True)
        raise
    return CaptureResult(
        output=str(out),
        frames=total,
        duration_s=total / fps,
        width=w,
        height=h,
        screenshot=str(shot) if shot else None,
    )

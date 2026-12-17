from __future__ import annotations

import re
import threading
import time
from email.message import Message
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import httpx

from app.exceptions import BadRequestError, JobCancelled
from app.services.ffmpeg import ProgressCb
from app.services.storage import unique_path

VIDEO_TYPES = ("video/", "application/octet-stream")


def _filename(response: httpx.Response) -> str:
    msg = Message()
    msg["content-disposition"] = response.headers.get("content-disposition", "")
    raw = msg.get_filename() or unquote(PurePosixPath(response.url.path).name)
    name = re.sub(r"[^\w.\- ()]", "_", PurePosixPath(raw).name).lstrip(". ")
    return name or "video.mp4"


def fetch(
    url: str,
    out_dir: Path,
    *,
    max_bytes: int,
    timeout_s: float,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Path:
    if urlsplit(url).scheme not in ("http", "https"):
        raise BadRequestError(f"only http/https URLs can be fetched: {url}")
    deadline = time.monotonic() + timeout_s
    out_dir.mkdir(parents=True, exist_ok=True)
    out: Path | None = None
    part: Path | None = None
    try:
        with (
            httpx.Client(transport=transport, timeout=timeout_s, follow_redirects=True) as client,
            client.stream("GET", url) as response,
        ):
            if response.is_error:
                raise BadRequestError(f"fetch failed: HTTP {response.status_code}")
            if not response.headers.get("content-type", "").lower().startswith(VIDEO_TYPES):
                raise BadRequestError("not a video")
            length = int(response.headers.get("content-length") or 0)
            if length > max_bytes:
                raise BadRequestError(f"download exceeds {max_bytes} bytes")
            out = unique_path(out_dir, _filename(response))
            part = out.with_name(out.name + ".part")
            done = 0
            with part.open("wb") as f:
                for chunk in response.iter_bytes():
                    if cancel is not None and cancel.is_set():
                        raise JobCancelled("cancelled")
                    if time.monotonic() > deadline:
                        raise BadRequestError(f"download timed out after {timeout_s} s")
                    done += len(chunk)
                    if done > max_bytes:
                        raise BadRequestError(f"download exceeds {max_bytes} bytes")
                    f.write(chunk)
                    if progress is not None and length:
                        progress(min(1.0, done / length))
        part.replace(out)
    except httpx.HTTPError as exc:
        _cleanup(out, part)
        raise BadRequestError(f"fetch failed: {exc}") from exc
    except BaseException:
        _cleanup(out, part)
        raise
    return out


def _cleanup(*paths: Path | None) -> None:
    for p in paths:
        if p is not None:
            p.unlink(missing_ok=True)

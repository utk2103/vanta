from __future__ import annotations

import importlib.util
import json
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_config
from app.exceptions import STDERR_TAIL_CHARS, FfmpegError, JobCancelled

ProgressCb = Callable[[float], None]

PREFIX = ["-nostdin", "-hide_banner", "-y", "-progress", "pipe:1", "-nostats"]


@dataclass
class FfmpegResult:
    argv: list[str]
    returncode: int
    stderr_tail: str
    stderr: str


def parse_out_time(line: str) -> float | None:
    key, _, value = line.strip().partition("=")
    if key != "out_time_us":
        return None
    try:
        return int(value) / 1_000_000
    except ValueError:
        return None


def _terminate(proc: subprocess.Popen[str]) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def _watch_cancel(proc: subprocess.Popen[str], cancel: threading.Event) -> None:
    while not cancel.wait(0.1):
        if proc.poll() is not None:
            return
    _terminate(proc)


def run_ffmpeg(
    args: list[str],
    *,
    duration_s: float | None = None,
    progress: ProgressCb | None = None,
    cancel: threading.Event | None = None,
) -> FfmpegResult:
    argv = [get_config().ffmpeg_bin, *PREFIX, *args]
    if cancel is not None and cancel.is_set():
        raise JobCancelled("cancelled before start")
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.stdout is not None and proc.stderr is not None
    stderr_chunks: list[str] = []
    stderr_reader = threading.Thread(target=lambda: stderr_chunks.extend(proc.stderr or ()), daemon=True)
    stderr_reader.start()
    if cancel is not None:
        threading.Thread(target=_watch_cancel, args=(proc, cancel), daemon=True).start()
    try:
        for line in proc.stdout:
            t = parse_out_time(line)
            if t is not None and progress is not None and duration_s:
                progress(max(0.0, min(1.0, t / duration_s)))
        returncode = proc.wait()
    except BaseException:
        _terminate(proc)
        raise
    stderr_reader.join()
    stderr = "".join(stderr_chunks)
    if cancel is not None and cancel.is_set() and returncode != 0:
        raise JobCancelled("cancelled")
    if returncode != 0:
        raise FfmpegError(argv, returncode, stderr)
    return FfmpegResult(argv=argv, returncode=returncode, stderr_tail=stderr[-STDERR_TAIL_CHARS:], stderr=stderr)


def ffprobe_json(path: Path, *extra: str) -> dict[str, Any]:
    argv = [
        get_config().ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        *(extra or ("-show_format", "-show_streams")),
        str(path),
    ]
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise FfmpegError(argv, proc.returncode, proc.stderr)
    data: dict[str, Any] = json.loads(proc.stdout)
    return data


@dataclass(frozen=True)
class Capabilities:
    ffmpeg_version: str
    encoders: frozenset[str]
    filters: frozenset[str]
    playwright: bool
    opencv: bool

    @property
    def has_libvmaf(self) -> bool:
        return "libvmaf" in self.filters


def _listing(flag: str) -> frozenset[str]:
    """Names from `ffmpeg -encoders` / `-filters`: second column of rows after the `------` separator."""
    out = subprocess.run(
        [get_config().ffmpeg_bin, "-hide_banner", flag], capture_output=True, text=True, check=True
    ).stdout
    _, _, rows = out.partition("------")
    return frozenset(parts[1] for line in rows.splitlines() if len(parts := line.split()) > 1)


@lru_cache(maxsize=1)
def capabilities() -> Capabilities:
    banner = subprocess.run(
        [get_config().ffmpeg_bin, "-hide_banner", "-version"], capture_output=True, text=True, check=True
    ).stdout.split()
    return Capabilities(
        ffmpeg_version=banner[2] if len(banner) > 2 else "",  # "ffmpeg version 9.0.2 Copyright ..."
        encoders=_listing("-encoders"),
        filters=_listing("-filters"),
        playwright=importlib.util.find_spec("playwright") is not None,
        opencv=importlib.util.find_spec("cv2") is not None,
    )

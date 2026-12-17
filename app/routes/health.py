from __future__ import annotations

import subprocess
from typing import Any

from fastapi import APIRouter

from app.config import get_config
from app.logger import logger
from app.services.ffmpeg import capabilities

router = APIRouter(tags=["meta"])


@router.get("/health")
def health() -> dict[str, Any]:
    cfg = get_config()
    base = {"service": cfg.app_name, "version": cfg.app_version}
    try:
        caps = capabilities()
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("ffmpeg unavailable: %s", exc)
        return {**base, "status": "degraded", "ffmpeg_version": None, "capabilities": None, "error": str(exc)}
    return {
        **base,
        "status": "ok",
        "ffmpeg_version": caps.ffmpeg_version,
        "capabilities": {
            "libx264": "libx264" in caps.encoders,
            "libx265": "libx265" in caps.encoders,
            "libvmaf": caps.has_libvmaf,
            "playwright": caps.playwright,
            "opencv": caps.opencv,
        },
    }

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from app.schemas.common import ORMModel

JobKind = Literal["compress", "reframe", "analyze", "quality", "capture", "fetch", "preset", "batch"]
JobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
JobOrigin = Literal["server", "cli"]


class JobOut(ORMModel):
    id: int
    kind: JobKind
    status: JobStatus
    origin: JobOrigin
    progress: float
    params: dict[str, Any]
    input_media_id: int | None
    output_media_id: int | None
    output_dir: str | None
    parent_id: int | None
    result: dict[str, Any] | None
    error: str | None
    ffmpeg_argv: list[str] | None
    stderr_tail: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

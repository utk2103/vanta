from __future__ import annotations

from datetime import datetime

from pydantic import AnyHttpUrl, BaseModel

from app.schemas.common import ORMModel


class VideoStream(BaseModel):
    codec: str
    width: int  # display width, after rotation
    height: int  # display height, after rotation
    fps: float
    pix_fmt: str
    rotation: int  # normalised to 0, 90, 180 or 270


class AudioStream(BaseModel):
    codec: str
    sample_rate: int
    channels: int
    bit_rate: int | None


class ProbeResult(BaseModel):
    path: str
    duration_s: float
    size_bytes: int
    format_name: str
    bit_rate: int | None
    video: VideoStream | None
    audio: AudioStream | None


class MediaOut(ORMModel):
    id: int
    path: str
    source: str
    size_bytes: int
    duration_s: float | None
    width: int | None
    height: int | None
    created_at: datetime


class RegisterPathRequest(BaseModel):
    path: str


class FetchRequest(BaseModel):
    url: AnyHttpUrl
    output_dir: str | None = None
    preset_id: int | None = None  # run this preset on the download once it succeeds (Ruling 18)

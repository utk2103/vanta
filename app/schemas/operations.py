from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ParamsModel
from app.schemas.media import ProbeResult

Aspect = Literal["1:1", "4:5", "9:16", "16:9"]


class CompressParams(ParamsModel):
    mode: Literal["target_size", "crf", "bitrate"] = "target_size"
    max_mb: float | None = Field(20, gt=0)
    crf: int = Field(23, ge=0, le=51)
    video_kbps: int | None = Field(None, gt=0)
    codec: Literal["h264", "h265"] = "h264"
    preset: Literal["ultrafast", "veryfast", "fast", "medium", "slow", "slower"] = "slow"
    audio: Literal["copy", "aac", "none"] = "aac"
    audio_kbps: int = Field(128, gt=0)

    @model_validator(mode="after")
    def _mode_needs_its_value(self) -> Self:
        if self.mode == "target_size" and self.max_mb is None:
            raise ValueError("mode 'target_size' requires max_mb")
        if self.mode == "bitrate" and self.video_kbps is None:
            raise ValueError("mode 'bitrate' requires video_kbps")
        return self


class CompressResult(BaseModel):
    output: str
    size_bytes: int
    attempts: int
    video_kbps: int | None
    met_target: bool
    argv: list[str]


class ReframeParams(ParamsModel):
    aspect: Aspect = "1:1"
    mode: Literal["smart", "center", "pad"] = "smart"
    scene_threshold: float = Field(0.3, gt=0, lt=1)
    crf: int = Field(18, ge=0, le=51)


class ReframeResult(BaseModel):
    output: str
    width: int
    height: int
    mode: Literal["smart", "center", "pad"]
    cuts: list[float]
    offsets: list[int]
    faces_found: bool


class Segment(BaseModel):
    start: float
    end: float


class Loudness(BaseModel):
    integrated_lufs: float
    lra: float
    true_peak_dbtp: float


class AnalysisResult(BaseModel):
    probe: ProbeResult
    scenes: list[float]
    bitrate_per_sec: list[float]
    keyframe_times: list[float]
    black: list[Segment]
    freeze: list[Segment]
    silence: list[Segment]
    loudness: Loudness | None
    contact_sheet: str


class QualityResult(BaseModel):
    metric: Literal["vmaf", "ssim_psnr"]
    vmaf: float | None
    ssim: float | None
    psnr: float | None


class OpRequest(BaseModel):
    media_id: int
    output_dir: str
    params: dict[str, Any] = Field(default_factory=dict)  # validated per op in the route


class QualityRequest(BaseModel):
    reference_media_id: int
    media_id: int


class BatchFilter(BaseModel):
    min_mb: float | None = None
    max_mb: float | None = None
    extensions: list[str] = Field(default_factory=lambda: [".mp4", ".mov", ".m4v", ".webm", ".mkv"])
    source_aspect: Aspect | None = None
    recursive: bool = True


class BatchRequest(BaseModel):
    root: str
    filter: BatchFilter = Field(default_factory=BatchFilter)
    op: Literal["compress", "reframe", "analyze", "preset"]
    params: dict[str, Any] = Field(default_factory=dict)
    preset_id: int | None = None
    output_dir: str

    @model_validator(mode="after")
    def _preset_needs_id(self) -> Self:
        if self.op == "preset" and self.preset_id is None:
            raise ValueError("op 'preset' requires preset_id")
        return self


class BatchSummary(BaseModel):
    total: int
    succeeded: int
    failed: int
    skipped: int
    failures: list[dict[str, Any]]

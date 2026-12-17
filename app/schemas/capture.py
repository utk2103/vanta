from __future__ import annotations

from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, Field

from app.schemas.common import ParamsModel


class CaptureParams(ParamsModel):
    url: AnyHttpUrl
    width: int = Field(1280, ge=200, le=3840)
    height: int = Field(720, ge=200, le=3840)
    device_scale_factor: float = Field(1.0, ge=1, le=3)
    duration_s: float = Field(10, gt=0, le=300)
    fps: int = Field(30, ge=1, le=60)
    wait_for: str = "networkidle"
    scroll: Literal["none", "smooth"] = "none"
    full_page_screenshot: bool = False


class CaptureResult(BaseModel):
    output: str
    frames: int
    duration_s: float
    width: int
    height: int
    screenshot: str | None


class CaptureRequest(BaseModel):
    params: CaptureParams
    output_dir: str | None = None
    preset_id: int | None = None  # run this preset on the capture once it succeeds (Ruling 18)

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class PresetStep(BaseModel):
    op: Literal["compress", "reframe", "analyze"]
    params: dict[str, Any] = Field(default_factory=dict)


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    steps: list[PresetStep] = Field(min_length=1)


class PresetOut(ORMModel):
    id: int
    name: str
    steps: list[PresetStep]
    created_at: datetime


class PresetRunRequest(BaseModel):
    media_id: int
    output_dir: str | None = None  # None: default_output_dir(media, "preset") (Ruling 16)

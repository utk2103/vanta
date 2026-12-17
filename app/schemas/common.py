from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ParamsModel(BaseModel):
    """Base for every *Params class: unknown fields are a 422, not silently dropped."""

    model_config = ConfigDict(extra="forbid")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

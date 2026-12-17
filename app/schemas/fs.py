from __future__ import annotations

from pydantic import BaseModel


class FsListing(BaseModel):
    path: str
    parent: str | None  # None at an allowed root
    dirs: list[str]  # absolute paths


class DefaultOutput(BaseModel):
    path: str

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from app.exceptions import BadRequestError, ForbiddenPathError, NotFoundError
from app.schemas.fs import FsListing

OP_FOLDER = {"compress": "compressed", "analyze": "analysis", "quality": "analysis", "preset": "processed"}
ASPECT_FOLDER = {"1:1": "square", "4:5": "portrait-4x5", "9:16": "vertical", "16:9": "landscape"}


def resolve_allowed(path: str | Path, roots: Sequence[Path]) -> Path:
    p = Path(path).expanduser().resolve(strict=False)
    for root in roots:
        r = Path(root).expanduser().resolve(strict=False)
        if p == r or p.is_relative_to(r):
            return p
    raise ForbiddenPathError(f"Path is outside the allowed roots: {p}")


def default_output_dir(src: Path, op: str, *, data_dir: Path, aspect: str | None = None) -> Path:
    folder = ASPECT_FOLDER.get(aspect or "") if op == "reframe" else OP_FOLDER.get(op)
    if folder is None:
        raise BadRequestError(f"No default output folder for op={op!r} aspect={aspect!r}")
    if src.resolve().is_relative_to(data_dir.resolve()):
        return data_dir / "outputs"
    return src.parent / folder


def unique_path(directory: Path, name: str) -> Path:
    """First free `name`, `stem-1.ext`, `stem-2.ext`, ... The returned path is reserved by creating it
    empty (O_EXCL), so concurrent jobs never pick the same output. Writers overwrite it; delete it on failure."""
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = directory / name, 0
    while True:
        try:
            os.close(os.open(candidate, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return candidate
        except FileExistsError:
            n += 1
            candidate = directory / f"{stem}-{n}{suffix}"


def output_path(src: Path, out_dir: Path, *, suffix: str = ".mp4") -> Path:
    """Never the input: unique_path only returns a name it created, so `src` itself gets `stem-1.ext`."""
    name = src.stem + suffix
    out_dir.mkdir(parents=True, exist_ok=True)
    return unique_path(out_dir, name)


def _allowed(path: Path, roots: Sequence[Path]) -> bool:
    try:
        resolve_allowed(path, roots)
    except ForbiddenPathError:
        return False
    return True


def list_dirs(path: Path, roots: Sequence[Path]) -> FsListing:
    p = resolve_allowed(path, roots)
    if not p.is_dir():
        raise NotFoundError(f"Not a directory: {p}")
    dirs = sorted(
        str(p / c.name) for c in p.iterdir() if c.is_dir() and not c.name.startswith(".") and _allowed(c, roots)
    )
    parent = str(p.parent) if p.parent != p and _allowed(p.parent, roots) else None
    return FsListing(path=str(p), parent=parent, dirs=dirs)

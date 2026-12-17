from __future__ import annotations

from pathlib import Path

import pytest

from app.exceptions import BadRequestError, ForbiddenPathError
from app.services.storage import default_output_dir, list_dirs, output_path, resolve_allowed, unique_path


def test_resolve_allowed_accepts_root_and_children(tmp_path: Path) -> None:
    assert resolve_allowed(tmp_path, [tmp_path]) == tmp_path.resolve()
    assert resolve_allowed(tmp_path / "a" / "b.mp4", [tmp_path]) == (tmp_path / "a" / "b.mp4").resolve()


def test_resolve_allowed_rejects_traversal(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(ForbiddenPathError):
        resolve_allowed(f"{root}/../etc", [root])


def test_resolve_allowed_rejects_symlink_out_of_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside)
    with pytest.raises(ForbiddenPathError):
        resolve_allowed(root / "link" / "x.mp4", [root])


def test_resolve_allowed_rejects_sibling_prefix(tmp_path: Path) -> None:
    with pytest.raises(ForbiddenPathError):
        resolve_allowed(tmp_path / "root-evil" / "x.mp4", [tmp_path / "root"])


def test_unique_path_sequence(tmp_path: Path) -> None:
    names = [unique_path(tmp_path, "a.mp4").name for _ in range(3)]
    assert names == ["a.mp4", "a-1.mp4", "a-2.mp4"]


def test_output_path_next_to_source_gets_a_new_name(tmp_media_dir: Path) -> None:
    """A fetched/captured mp4 lives in DATA_DIR/outputs, which is also its default output dir (Ruling 10/16):
    the output takes the next free name and the input is never touched."""
    src = tmp_media_dir / "x.mp4"
    src.write_bytes(b"src")
    assert output_path(src, src.parent) == src.parent / "x-1.mp4"
    upper = tmp_media_dir / "Y.MP4"
    upper.write_bytes(b"src")
    out = output_path(upper, upper.parent, suffix=".MP4")
    assert out != upper and out.name == "Y-1.MP4"
    assert src.read_bytes() == b"src" and upper.read_bytes() == b"src"


def test_output_path_creates_dir_and_never_overwrites(tmp_media_dir: Path) -> None:
    src = tmp_media_dir / "clip-1 (1).mov"
    out_dir = tmp_media_dir / "compressed"
    first = output_path(src, out_dir)
    assert first == out_dir / "clip-1 (1).mp4"
    assert output_path(src, out_dir) == out_dir / "clip-1 (1)-1.mp4"


def test_default_output_dir(tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert default_output_dir(tmp_path / "gen-vids" / "a.mp4", "reframe", data_dir=data, aspect="1:1") == (
        tmp_path / "gen-vids" / "square"
    )
    assert default_output_dir(tmp_path / "v" / "a.mp4", "compress", data_dir=data) == tmp_path / "v" / "compressed"
    assert default_output_dir(data / "uploads" / "a.mp4", "compress", data_dir=data) == data / "outputs"
    with pytest.raises(BadRequestError):
        default_output_dir(tmp_path / "a.mp4", "nope", data_dir=data)


def test_list_dirs(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / "a").mkdir()
    (tmp_path / "f.txt").write_text("x")
    listing = list_dirs(tmp_path, [tmp_path])
    assert listing.dirs == [str(tmp_path.resolve() / "a"), str(tmp_path.resolve() / "b")]
    assert listing.parent is None
    assert list_dirs(tmp_path / "a", [tmp_path]).parent == str(tmp_path.resolve())

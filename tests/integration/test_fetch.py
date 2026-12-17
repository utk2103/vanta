from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from app.exceptions import BadRequestError
from app.services.fetch import fetch

BODY = b"\x00\x00\x00\x18ftypmp42" + b"x" * 5000
MB = 1024 * 1024


def video_transport(headers: dict[str, str] | None = None, body: bytes | Iterator[bytes] = BODY) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "video/mp4", **(headers or {})}, content=body)

    return httpx.MockTransport(handler)


def test_saves_with_content_disposition_name(tmp_path: Path) -> None:
    seen: list[float] = []
    t = video_transport({"content-disposition": 'attachment; filename="My clip (1).mp4"'})
    out = fetch("https://x.test/dl?id=3", tmp_path, max_bytes=MB, timeout_s=5, progress=seen.append, transport=t)
    assert out == tmp_path / "My clip (1).mp4"
    assert out.read_bytes() == BODY
    assert seen[-1] == 1.0
    assert list(tmp_path.glob("*.part")) == []


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://x.test/media/a%20b%3Bc.mp4?sig=1", "a b_c.mp4"),
        ("https://x.test/", "video.mp4"),
        ("https://x.test/..", "video.mp4"),
    ],
)
def test_name_from_url_path_is_sanitised(tmp_path: Path, url: str, name: str) -> None:
    out = fetch(url, tmp_path, max_bytes=MB, timeout_s=5, transport=video_transport())
    assert out == tmp_path / name


def test_existing_name_is_not_overwritten(tmp_path: Path) -> None:
    (tmp_path / "clip.mp4").write_bytes(b"keep")
    out = fetch("https://x.test/clip.mp4", tmp_path, max_bytes=MB, timeout_s=5, transport=video_transport())
    assert out == tmp_path / "clip-1.mp4"
    assert (tmp_path / "clip.mp4").read_bytes() == b"keep"


def test_body_over_max_bytes_leaves_no_file(tmp_path: Path) -> None:
    t = video_transport(body=iter([b"x" * 600, b"x" * 600]))  # streamed, no content-length
    with pytest.raises(BadRequestError):
        fetch("https://x.test/big.mp4", tmp_path, max_bytes=1000, timeout_s=5, transport=t)
    assert list(tmp_path.iterdir()) == []


def test_html_is_not_a_video(tmp_path: Path) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>"))
    with pytest.raises(BadRequestError, match="not a video"):
        fetch("https://x.test/page", tmp_path, max_bytes=MB, timeout_s=5, transport=t)
    assert list(tmp_path.iterdir()) == []


def test_http_error_status_is_bad_request(tmp_path: Path) -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(404))
    with pytest.raises(BadRequestError):
        fetch("https://x.test/gone.mp4", tmp_path, max_bytes=MB, timeout_s=5, transport=t)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("url", ["ftp://x.test/a.mp4", "blob:https://x.test/1234", "file:///etc/passwd"])
def test_non_http_schemes_rejected(tmp_path: Path, url: str) -> None:
    with pytest.raises(BadRequestError):
        fetch(url, tmp_path, max_bytes=MB, timeout_s=5, transport=video_transport())

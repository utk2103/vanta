from __future__ import annotations

import functools
import http.server
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.capture import CaptureParams

PAGE = """<!doctype html><html><head><style>
body { margin: 0; height: 3000px; background: #222; }
.box { width: 100px; height: 100px; background: lime; animation: move 1s linear infinite alternate; }
@keyframes move { from { transform: translateX(0); } to { transform: translateX(400px); } }
</style></head><body><div class="box"></div></body></html>"""


@pytest.fixture
def page_url(tmp_path: Path) -> Iterator[str]:
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(PAGE)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/index.html"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def chromium() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    try:
        with sync_api.sync_playwright() as p:
            p.chromium.launch(headless=True).close()
    except Exception as exc:
        pytest.skip(f"chromium not launchable: {exc}")


@pytest.mark.usefixtures("chromium")
def test_capture_produces_exact_frames(page_url: str, tmp_path: Path) -> None:
    from app.services.capture import capture
    from app.services.ffmpeg import ffprobe_json
    from app.services.probe import probe

    out_dir = tmp_path / "caps"
    out_dir.mkdir()
    seen: list[float] = []
    params = CaptureParams.model_validate(
        {"url": page_url, "duration_s": 2, "fps": 10, "width": 640, "height": 360, "full_page_screenshot": True}
    )
    result = capture(params, out_dir, progress=seen.append)

    assert result.frames == 20
    counted = ffprobe_json(Path(result.output), "-count_frames", "-select_streams", "v:0", "-show_streams")
    assert int(counted["streams"][0]["nb_read_frames"]) == 20
    info = probe(Path(result.output))
    assert info.video is not None
    assert (info.video.width, info.video.height) == (640, 360)
    assert 1.6 <= info.duration_s <= 2.4
    assert result.screenshot is not None and Path(result.screenshot).stat().st_size > 0
    assert seen and seen[-1] == 1.0


@pytest.mark.usefixtures("chromium")
def test_capture_cancel_removes_output(page_url: str, tmp_path: Path) -> None:
    from app.exceptions import JobCancelled
    from app.services.capture import capture

    cancel = threading.Event()
    params = CaptureParams.model_validate({"url": page_url, "duration_s": 5, "fps": 10, "scroll": "smooth"})
    with pytest.raises(JobCancelled):
        capture(params, tmp_path, progress=lambda p: cancel.set() if p > 0.1 else None, cancel=cancel)
    assert list(tmp_path.glob("*.mp4")) == []


def test_capture_rejects_file_url() -> None:
    with pytest.raises(ValidationError):
        CaptureParams.model_validate({"url": "file:///etc/passwd"})

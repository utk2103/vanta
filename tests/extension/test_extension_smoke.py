import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

EXT = Path(__file__).resolve().parents[2] / "extension"
SEEN: list[tuple[str, str | None]] = []
POSTS: list[dict] = []
FAIL_PRESET_RUNS = [1]  # the first presets/{id}/run answers 500, to exercise "Retry upload"


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self._send({})

    def do_GET(self):
        SEEN.append((self.path, self.headers.get("Authorization")))
        if self.path.startswith("/health"):
            self._send({"status": "ok"})
        elif self.path.startswith("/api/v1/presets"):
            self._send([{"id": 1, "name": "web", "steps": []}])
        elif self.path.startswith("/api/v1/fs/default-output"):
            if "media_id=" in self.path:
                self._send({"path": "/tmp/out"})
            else:  # like the real API: media_id is required
                self._send({"detail": [{"loc": ["query", "media_id"], "msg": "Field required"}]}, 422)
        else:
            self._send({})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        ctype = self.headers.get("Content-Type", "")
        POSTS.append({
            "method": "POST",
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "ctype": ctype,
            "json": json.loads(raw) if ctype.startswith("application/json") else None,
            "raw": raw,
        })
        if "/run" in self.path and FAIL_PRESET_RUNS[0] > 0:
            FAIL_PRESET_RUNS[0] -= 1
            self._send({"detail": "boom"}, 500)
            return
        self._send({"id": 1})

    def log_message(self, *a):
        pass


def test_popup_shows_online():
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    with sync_playwright() as p, tempfile.TemporaryDirectory() as profile:
        ctx = p.chromium.launch_persistent_context(
            profile,
            headless=False,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--headless=new"],
        )
        try:
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
            ext_id = sw.url.split("/")[2]
            page = ctx.new_page()
            page.goto(f"chrome-extension://{ext_id}/options.html")
            page.evaluate(
                "([u]) => chrome.storage.local.set({serverUrl: u, token: 'tok'})", [url]
            )
            page.goto(f"chrome-extension://{ext_id}/popup.html")
            expect(page.locator("#status")).to_have_text("online")
            expect(page.locator("#preset option")).to_have_count(2)
            expect(page.locator("#out")).to_have_value("")  # blank = server default
            assert not any(path.startswith("/api/v1/fs/default-output") for path, _ in SEEN)
            page.select_option("#preset", "1")
            page.click("#capture")
            expect(page.locator("#msg")).to_contain_text("Capture job")
            cap = next(p for p in POSTS if p["path"] == "/api/v1/capture")
            assert cap["auth"] == "Bearer tok"
            assert cap["json"]["output_dir"] is None
            assert cap["json"]["preset_id"] == 1
            assert {"url", "width", "height", "duration_s", "fps"} <= cap["json"]["params"].keys()
            page.evaluate("() => chrome.storage.local.set({lastOutputDir: '/tmp/last', defaultPreset: '1'})")
            page.goto(f"chrome-extension://{ext_id}/ask.html?src=http%3A%2F%2Fx%2Fv.mp4")
            expect(page.locator("#out")).to_have_value("/tmp/last")
            expect(page.locator("#preset")).to_have_value("1")  # stored default preset preselected
            page.fill("#out", "/tmp/x")
            page.click("#send")
            expect(page.locator("#msg")).to_have_text("Sent")
            fetch = next(p for p in POSTS if p["path"] == "/api/v1/media/fetch")
            assert fetch["auth"] == "Bearer tok"
            assert fetch["json"] == {"url": "http://x/v.mp4", "output_dir": "/tmp/x", "preset_id": 1}
            assert any(path == "/health" for path, _ in SEEN)
            assert ("/api/v1/presets", "Bearer tok") in SEEN

            # Record tab + preset: upload as tab-record, preset run with output_dir null (server default);
            # a failed preset call is retried without re-uploading.
            err = page.evaluate(
                """async () => {
                    const api = await import('./api.js');
                    const cfg = await api.getCfg();
                    const done = {};
                    const blob = new Blob(['webm'], {type: 'video/webm'});
                    let err = '';
                    try { await api.uploadRecording(cfg, blob, '', '1', undefined, done); } catch (e) { err = e.message; }
                    const r = await api.uploadRecording(cfg, blob, '', '1', undefined, done);
                    return [err, r.media.id, r.job.id];
                }"""
            )
            assert "HTTP 500" in err[0] and err[1:] == [1, 1]
            uploads = [p for p in POSTS if p["path"] == "/api/v1/media"]
            assert len(uploads) == 1
            assert b'name="source"\r\n\r\ntab-record' in uploads[0]["raw"]
            runs = [p for p in POSTS if p["path"] == "/api/v1/presets/1/run"]
            assert len(runs) == 2 and all(r["json"] == {"media_id": 1, "output_dir": None} for r in runs)
        finally:
            ctx.close()
            srv.shutdown()

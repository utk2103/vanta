from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, get_config
from app.db.models import Job, Media
from app.db.session import SessionLocal
from app.exceptions import ForbiddenPathError
from app.main import create_app


def test_http_error_handler_and_cors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VANTA_EXTENSION_ID", "abcdef")
    get_config.cache_clear()
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise ForbiddenPathError("nope")

    client = TestClient(app)
    res = client.get("/boom")
    assert res.status_code == 403
    assert res.json() == {"error": "ForbiddenPathError", "detail": "nope"}
    pre = client.options(
        "/boom", headers={"Origin": "chrome-extension://abcdef", "Access-Control-Request-Method": "GET"}
    )
    assert pre.headers["access-control-allow-origin"] == "chrome-extension://abcdef"
    get_config.cache_clear()


def test_settings_db_roundtrip(settings: AppConfig) -> None:
    with SessionLocal() as db:
        media = Media(path="/x/a.mp4", source="path", size_bytes=1)
        db.add(media)
        db.flush()
        db.add(Job(kind="compress", params={}, input_media_id=media.id))
        db.commit()
        job = db.query(Job).one()
        assert (job.user_id, job.status, job.origin, job.progress) == ("local", "queued", "server", 0.0)
        assert db.get_bind().url.database is not None and str(settings.data_dir.parent) in db.get_bind().url.database

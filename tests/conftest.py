from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.config import AppConfig, get_config


@pytest.fixture(autouse=True)
def isolated_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never read or write the checkout's real PROJECT_ROOT/.env from tests (it may hold a real token/roots)."""
    import app.config

    env = tmp_path / "isolated.env"
    monkeypatch.setattr(app.config, "ENV_FILE", env)
    get_config.cache_clear()
    return env


@pytest.fixture
def tmp_media_dir(tmp_path: Path) -> Path:
    d = tmp_path / "vid samples (1) ü"
    d.mkdir()
    return d


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AppConfig]:
    """Points config + DB at tmp dirs. Rebinds SessionLocal to a fresh tmp SQLite DB with all tables created."""
    from app.db import session
    from app.db.session import Base

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_url = f"sqlite:///{tmp_path / 'vanta.db'}"
    monkeypatch.setenv("VANTA_DATA_DIR", str(data_dir))
    monkeypatch.setenv("VANTA_DATABASE_URL", db_url)
    monkeypatch.setenv("VANTA_ALLOWED_ROOTS", json.dumps([str(tmp_path)]))
    get_config.cache_clear()

    engine = session.make_engine(db_url)
    Base.metadata.create_all(engine)
    old_engine = session.engine
    monkeypatch.setattr(session, "engine", engine)
    session.SessionLocal.configure(bind=engine)
    try:
        yield get_config()
    finally:
        session.SessionLocal.configure(bind=old_engine)
        engine.dispose()
        get_config.cache_clear()

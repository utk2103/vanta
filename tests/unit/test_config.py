from __future__ import annotations

from pathlib import Path

import pytest

from app.config import ensure_api_token, get_config


def test_tests_never_see_the_real_env_file() -> None:
    import app.config

    assert app.config.ENV_FILE != app.config.PROJECT_ROOT / ".env"


def test_ensure_api_token_generates_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VANTA_API_TOKEN", raising=False)  # "" would be ignored (env_ignore_empty)
    get_config.cache_clear()
    env = tmp_path / ".env"
    token = ensure_api_token(env)
    assert len(token) >= 40
    assert f"VANTA_API_TOKEN='{token}'" in env.read_text() or f"VANTA_API_TOKEN={token}" in env.read_text()
    assert get_config().api_token == token
    assert ensure_api_token(env) == token
    get_config.cache_clear()


def test_ensure_api_token_keeps_existing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VANTA_API_TOKEN", "abc")
    get_config.cache_clear()
    env = tmp_path / ".env"
    assert ensure_api_token(env) == "abc"
    assert not env.exists()
    get_config.cache_clear()


def test_settings_fixture_points_at_tmp(settings, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert settings.data_dir == tmp_path / "data"
    assert settings.allowed_roots == [tmp_path]
    assert str(tmp_path) in settings.database_url


def _clear_vanta_env(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    for k in list(os.environ):
        if k.startswith("VANTA_"):
            monkeypatch.delenv(k)


def test_env_example_copy_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """README quickstart: `cp .env.example .env` must not break startup (empty values fall back to defaults)."""
    from app.config import PROJECT_ROOT, AppConfig

    _clear_vanta_env(monkeypatch)
    env = tmp_path / ".env"
    env.write_text((PROJECT_ROOT / ".env.example").read_text())
    cfg = AppConfig(_env_file=env)  # type: ignore[call-arg]
    assert cfg.max_concurrent_jobs >= 1
    assert cfg.api_token == ""
    assert cfg.data_dir == PROJECT_ROOT / "data"


def test_default_paths_do_not_depend_on_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import PROJECT_ROOT, AppConfig

    _clear_vanta_env(monkeypatch)
    seen = set()
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        monkeypatch.chdir(tmp_path / d)
        cfg = AppConfig(_env_file=None)  # type: ignore[call-arg]
        seen.add((cfg.data_dir, cfg.database_url))
    assert seen == {(PROJECT_ROOT / "data", f"sqlite:///{PROJECT_ROOT / 'data' / 'vanta.db'}")}
    assert PROJECT_ROOT.is_absolute() and (PROJECT_ROOT / "pyproject.toml").is_file()
    assert AppConfig.model_config["env_file"] == PROJECT_ROOT / ".env"


def test_env_override_still_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import AppConfig

    _clear_vanta_env(monkeypatch)
    monkeypatch.setenv("VANTA_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("VANTA_DATABASE_URL", "sqlite:///x.db")
    cfg = AppConfig(_env_file=None)  # type: ignore[call-arg]
    assert cfg.data_dir == tmp_path / "d" and cfg.database_url == "sqlite:///x.db"


def test_token_cli_same_from_any_cwd(settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    """`vanta token` writes/reads PROJECT_ROOT/.env (patched to a tmp file here), whatever the cwd."""
    import app.config as config
    from vanta.cli import main

    env_file = tmp_path / "root" / ".env"
    env_file.parent.mkdir()
    monkeypatch.setattr(config, "ENV_FILE", env_file)
    tokens = []
    for d in ("x", "y"):
        (tmp_path / d).mkdir()
        monkeypatch.chdir(tmp_path / d)
        monkeypatch.delenv("VANTA_API_TOKEN", raising=False)
        get_config.cache_clear()
        assert main(["token"]) == 0
        tokens.append(capsys.readouterr().out.strip())
        assert not (tmp_path / d / ".env").exists()
    assert tokens[0] == tokens[1] and len(tokens[0]) >= 40
    assert tokens[0] in env_file.read_text()

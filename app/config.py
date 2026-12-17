from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from dotenv import set_key
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.logger import logger

# Ruling 17: data, DB and .env are anchored to the checkout, so CLI, server and `vanta token` share
# state whatever the cwd.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VANTA_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        frozen=True,
        extra="ignore",
    )

    app_name: str = "Vanta API"
    app_version: str = "0.1.0"

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'vanta.db'}"
    data_dir: Path = PROJECT_ROOT / "data"
    allowed_roots: list[Path] = Field(default_factory=lambda: [Path("/Users/comify/Work/3-Resources/")])

    api_token: str = ""
    allow_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    extension_id: str = ""

    max_concurrent_jobs: int = Field(default_factory=lambda: max(1, (os.cpu_count() or 1) // 2))
    fetch_max_mb: int = 2048
    fetch_timeout_s: float = 300

    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return AppConfig(_env_file=ENV_FILE)


def ensure_api_token(env_path: Path | None = None) -> str:
    env_path = env_path or ENV_FILE
    token = get_config().api_token
    if token:
        return token
    token = secrets.token_urlsafe(32)
    env_path.touch(mode=0o600, exist_ok=True)
    set_key(str(env_path), "VANTA_API_TOKEN", token)
    # The env var makes the new token visible even when env_path is not the .env pydantic reads.
    os.environ["VANTA_API_TOKEN"] = token
    get_config.cache_clear()
    logger.warning("Generated API token (saved to %s): %s", env_path, token)
    return token

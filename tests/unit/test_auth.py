from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.config import get_config
from app.exceptions import UnauthorizedError
from app.services.auth import require_token


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("VANTA_API_TOKEN", "s3cret")
    get_config.cache_clear()
    yield "s3cret"
    get_config.cache_clear()


def test_valid_token_returns_local_user(token: str) -> None:
    assert require_token(f"Bearer {token}") == "local"


@pytest.mark.parametrize("header", [None, "", "Bearer wrong", "s3cret", "Bearer s3cretü"])
def test_wrong_or_missing_token(token: str, header: str | None) -> None:
    with pytest.raises(UnauthorizedError):
        require_token(header)


def test_unset_server_token_rejects_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VANTA_API_TOKEN", raising=False)
    get_config.cache_clear()
    with pytest.raises(UnauthorizedError):
        require_token("Bearer ")
    get_config.cache_clear()

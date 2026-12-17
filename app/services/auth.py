from __future__ import annotations

import secrets

from fastapi import Header

from app.config import get_config
from app.db.models import LOCAL_USER
from app.exceptions import UnauthorizedError


def require_token(authorization: str | None = Header(None)) -> str:
    """Bearer-token gate for /api/v1. Returns the user_id (single local user in v1)."""
    token = get_config().api_token
    if not token or not authorization:
        raise UnauthorizedError("Missing or invalid bearer token")
    if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise UnauthorizedError("Missing or invalid bearer token")
    return LOCAL_USER

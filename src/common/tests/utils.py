import os
from collections.abc import Iterator
from contextlib import contextmanager
from time import time
from typing import Any
from unittest.mock import patch

import jwt

from src.app_state import AppState
from src.common.auth import JWT_ALGORITHM, SHARE_INDEX_CLAIM
from src.config import settings


def create_jwt_token(
    secret: bytes, iat: float | None = None, share_index: int | None = None
) -> str:
    claims: dict[str, Any] = {'iat': int(time() if iat is None else iat)}
    if share_index is not None:
        claims[SHARE_INDEX_CLAIM] = share_index
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def sidecar_auth_headers(share_index: int) -> dict[str, str]:
    """
    Returns auth headers of the sidecar with given share index.
    Adds a random secret for this share index to AppState if missing.
    """
    secret = AppState().sidecar_jwt_secrets.setdefault(share_index, os.urandom(32))
    return {'Authorization': f'Bearer {create_jwt_token(secret, share_index=share_index)}'}


@contextmanager
def patch_settings(key: str, value: Any) -> Iterator[None]:
    """
    Temporarily overrides a settings attribute.
    Settings is a global singleton, so direct assignment leaks into other tests.
    """
    with patch.object(settings, key, value):
        yield

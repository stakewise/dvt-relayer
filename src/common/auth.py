import os
import re
from binascii import unhexlify
from pathlib import Path
from time import time

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.app_state import AppState
from src.config import settings

JWT_ALGORITHM = 'HS256'
JWT_SECRET_MIN_LENGTH = 32
# Sidecar secret file name: `sidecar-<share_index>.hex`
SIDECAR_JWT_SECRET_FILE_PATTERN = re.compile(r'sidecar-(\d+)\.hex')

# Claim in sidecar tokens, binds the token to the share index of a DVT operator
SHARE_INDEX_CLAIM = 'share_index'

bearer_scheme = HTTPBearer(auto_error=False)


def load_jwt_secret() -> bytes:
    """
    Loads the Operator JWT secret.
    """
    return _read_jwt_secret(settings.jwt_secret_file)


def load_sidecar_jwt_secrets(operator_secret: bytes) -> dict[int, bytes]:
    """
    Loads JWT secrets of DVT sidecars from directory.
    Each sidecar has its own secret file named `sidecar-<share_index>.hex`.
    Returns mapping share index -> secret.
    """
    secrets_dir = Path(settings.sidecar_jwt_secrets_dir)
    if not secrets_dir.is_dir():
        raise ValueError(f"Can't open sidecar JWT secrets directory. Path: {secrets_dir}")

    secrets: dict[int, bytes] = {}
    # Check all `.hex` files, so that a misnamed secret file is not skipped silently
    for secret_file in sorted(secrets_dir.glob('*.hex')):
        match = SIDECAR_JWT_SECRET_FILE_PATTERN.fullmatch(secret_file.name)
        if match is None:
            raise ValueError(
                f'Sidecar JWT secret file name must be sidecar-<share_index>.hex. '
                f'Path: {secret_file}'
            )
        share_index = int(match.group(1))
        if share_index in secrets:
            raise ValueError(f'Duplicate sidecar JWT secret for share index {share_index}')
        secrets[share_index] = _read_jwt_secret(str(secret_file))

    if len(secrets) < settings.signature_threshold:
        raise ValueError(
            f'Found {len(secrets)} sidecar JWT secrets in {secrets_dir}, '
            f'expected at least SIGNATURE_THRESHOLD={settings.signature_threshold}'
        )

    # Shared secrets would let one sidecar impersonate another or call the Operator endpoints
    all_secrets = [operator_secret, *secrets.values()]
    if len(set(all_secrets)) != len(all_secrets):
        raise ValueError('Sidecar JWT secrets must be unique and differ from the Operator secret')

    return secrets


def _read_jwt_secret(path: str) -> bytes:
    """
    Reads hex-encoded JWT secret from file, the same format as Engine API `jwt.hex`.
    Generate with `openssl rand -hex 32`.
    """
    if not os.path.isfile(path):
        raise ValueError(f"Can't open JWT secret file. Path: {path}")

    with open(path, 'r', encoding='utf-8') as f:
        secret_hex = f.read().strip().removeprefix('0x')
    try:
        secret = unhexlify(secret_hex)
    except ValueError as e:
        raise ValueError(f'JWT secret must be a hex string. Path: {path}') from e

    if len(secret) < JWT_SECRET_MIN_LENGTH:
        raise ValueError(f'JWT secret must be at least {JWT_SECRET_MIN_LENGTH} bytes. Path: {path}')
    return secret


async def verify_operator_jwt(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> None:
    """
    Checks Operator `Authorization: Bearer <token>` header.
    Token must be signed with HS256 and contain fresh `iat` claim.
    """
    if credentials is None:
        raise _unauthorized('Missing bearer token')

    _decode_token(credentials.credentials, AppState().jwt_secret)


async def verify_sidecar_jwt(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> int:
    """
    Checks sidecar `Authorization: Bearer <token>` header.
    Token must contain `share_index` claim, be signed with HS256 using the secret
    of that share index and contain fresh `iat` claim.
    Returns the share index of the authenticated sidecar.
    """
    if credentials is None:
        raise _unauthorized('Missing bearer token')

    # Read the claim before verification to pick the secret, then verify with that secret
    try:
        unverified_claims = jwt.decode(
            credentials.credentials,
            algorithms=[JWT_ALGORITHM],
            options={'verify_signature': False},
        )
    except jwt.PyJWTError as e:
        raise _unauthorized('Invalid token') from e

    share_index = unverified_claims.get(SHARE_INDEX_CLAIM)
    # bool is a subclass of int
    if not isinstance(share_index, int) or isinstance(share_index, bool):
        raise _unauthorized('Invalid token')

    secret = AppState().sidecar_jwt_secrets.get(share_index)
    if secret is None:
        raise _unauthorized('Invalid token')

    _decode_token(credentials.credentials, secret)
    return share_index


def _decode_token(token: str, secret: bytes) -> dict:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={'require': ['iat']},
            # PyJWT rejects any future `iat` by default, allow clock skew
            leeway=settings.jwt_iat_tolerance,
        )
    except jwt.PyJWTError as e:
        raise _unauthorized('Invalid token') from e

    # PyJWT validates that `iat` is int-convertible, but returns the raw value
    if abs(time() - int(claims['iat'])) > settings.jwt_iat_tolerance:
        raise _unauthorized('Stale token')

    return claims


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={'WWW-Authenticate': 'Bearer'},
    )

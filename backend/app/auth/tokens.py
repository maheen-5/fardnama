"""Access tokens (JWT, HS256) and refresh tokens.

Access token   15 minutes. Claims: sub (user id), role, tv (token_version), iat, exp, jti.
               Kept by the client in memory only and sent as ``Authorization: Bearer ...``.
Refresh token  32 random bytes, 7 days, stored server-side only as its SHA-256, sent to the
               browser as an HttpOnly, SameSite=Strict cookie limited to /api/auth. Rotated on
               every use (see app.auth.service).

The signing secret is read from ``FARDNAMA_JWT_SECRET_FILE`` (default /run/secrets/jwt_secret,
a Docker secret). With ``APP_ENV=development`` and no file, a random secret is generated under the
development data directory, as app.runtime does for the master key. Outside development a missing
secret is an error: the auth endpoints answer 503.
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import jwt

from app.config import get_settings

logger = logging.getLogger(__name__)

SECRET_FILE_ENV = "FARDNAMA_JWT_SECRET_FILE"
DEFAULT_SECRET_FILE = "/run/secrets/jwt_secret"
ALGORITHM = "HS256"
ISSUER = "fardnama"
ACCESS_TTL_SECONDS = 15 * 60
REFRESH_TTL_SECONDS = 7 * 24 * 3600
MIN_SECRET_BYTES = 32


class AuthNotConfigured(RuntimeError):
    """No usable JWT secret on a non-development server."""


class TokenError(Exception):
    """The access token is missing, malformed, expired or signed with another key."""


@dataclass(frozen=True)
class AccessClaims:
    user_id: str
    role: str
    token_version: int
    jti: str


_lock = threading.Lock()
_secret: Optional[bytes] = None


def _dev_secret_path() -> Path:
    return Path(os.getenv("FARDNAMA_DEV_DATA_DIR", "data")) / "dev_jwt_secret.hex"


def _read_secret(path: Path) -> bytes:
    text = path.read_text(encoding="utf-8").strip()
    try:
        value = bytes.fromhex(text)
    except ValueError:
        value = text.encode("utf-8")
    if len(value) < MIN_SECRET_BYTES:
        raise AuthNotConfigured(f"the JWT secret must be at least {MIN_SECRET_BYTES} bytes")
    return value


def load_secret() -> bytes:
    path = Path(os.getenv(SECRET_FILE_ENV) or DEFAULT_SECRET_FILE)
    if path.is_file():
        return _read_secret(path)
    if get_settings().app_env != "development":
        raise AuthNotConfigured("the JWT secret file is missing")
    dev = _dev_secret_path()
    if not dev.exists():
        dev.parent.mkdir(parents=True, exist_ok=True)
        dev.write_text(secrets.token_hex(32), encoding="utf-8")
        try:
            dev.chmod(0o600)
        except OSError:
            pass
        logger.warning("Generated a DEVELOPMENT JWT secret at %s. Do not use it in deployment.",
                       dev)
    return _read_secret(dev)


def get_secret() -> bytes:
    global _secret
    if _secret is None:
        with _lock:
            if _secret is None:
                _secret = load_secret()
    return _secret


def reset_secret() -> None:
    """Forget the cached secret (tests, or after rotating the secret file)."""
    global _secret
    with _lock:
        _secret = None


def issue_access_token(user_id: str, role: str, token_version: int,
                       now: Optional[float] = None) -> str:
    now = int(now if now is not None else time.time())
    claims = {
        "sub": user_id, "role": role, "tv": int(token_version), "iss": ISSUER,
        "iat": now, "exp": now + ACCESS_TTL_SECONDS, "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, get_secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> AccessClaims:
    try:
        claims = jwt.decode(
            token, get_secret(), algorithms=[ALGORITHM], issuer=ISSUER,
            options={"require": ["sub", "role", "tv", "exp", "iat", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenError("invalid or expired access token") from exc
    if claims["role"] not in ("victim", "admin") or not isinstance(claims["tv"], int):
        raise TokenError("invalid access token claims")
    return AccessClaims(str(claims["sub"]), claims["role"], claims["tv"], str(claims["jti"]))


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def refresh_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

"""Sign-up, login, token refresh, logout and "who am I" (Section 11).

    POST /api/auth/signup    create a VICTIM account and sign in (admins are made with the CLI)
    POST /api/auth/login     email + password -> access token (+ refresh cookie)
    POST /api/auth/refresh   refresh cookie -> new access token (+ new refresh cookie)
    POST /api/auth/logout    end every session of the caller (needs the access token)
    GET  /api/auth/me        the caller's id, email and role

The refresh token travels only in the ``fardnama_refresh`` cookie: HttpOnly (scripts cannot read
it), SameSite=Strict, Path=/api/auth (it is sent to these endpoints and nowhere else) and Secure
unless the API is reached on localhost. Passwords and tokens are never logged.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import passwords, ratelimit, tokens
from app.auth.deps import AUTH_NOT_CONFIGURED, CurrentUser, current_user
from app.auth.service import (
    AuthService,
    EmailTaken,
    InvalidCredentials,
    InvalidRefreshToken,
    IssuedSession,
)
from app.database.orm import UserRow
from app.runtime import Runtime, runtime_dependency

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_NAME = "fardnama_refresh"
COOKIE_PATH = "/api/auth"
LOGIN_FAILED = ("Email or password is incorrect, or the account is locked for a while "
                "after too many attempts.")
TOO_MANY = "Too many attempts. Please wait a few minutes and try again."
SESSION_EXPIRED = "Your session has ended. Please sign in again."
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class Credentials(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., max_length=1024)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _secure_cookie(request: Request) -> bool:
    """Secure unless the API is reached on localhost; FARDNAMA_COOKIE_SECURE=1/0 forces it."""
    forced = os.getenv("FARDNAMA_COOKIE_SECURE", "").strip().lower()
    if forced in ("1", "true", "yes"):
        return True
    if forced in ("0", "false", "no"):
        return False
    return (request.url.hostname or "") not in LOCAL_HOSTS


def _set_refresh_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME, token, max_age=tokens.REFRESH_TTL_SECONDS, path=COOKIE_PATH,
        httponly=True, samesite="strict", secure=_secure_cookie(request),
    )


def _clear_refresh_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH, httponly=True, samesite="strict",
                           secure=_secure_cookie(request))


def _user_json(user: UserRow) -> dict:
    return {"id": user.id, "email": user.email, "role": user.role}


def _session_json(issued: IssuedSession) -> dict:
    return {"access_token": issued.access_token, "token_type": "bearer",
            "expires_in": tokens.ACCESS_TTL_SECONDS, "user": _user_json(issued.user)}


def _check_configured() -> None:
    try:
        tokens.get_secret()
    except tokens.AuthNotConfigured as exc:
        logger.error("Auth is not configured: %s", exc)
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED) from exc


@router.post("/signup", status_code=201)
def signup(body: Credentials, request: Request, response: Response,
           runtime: Runtime = Depends(runtime_dependency)):
    """Create a victim account. Admin accounts cannot be created through the API."""
    _check_configured()
    if not ratelimit.allow("signup", _client_ip(request), body.email):
        raise HTTPException(status_code=429, detail=TOO_MANY)
    try:
        with runtime.session_factory.begin() as session:
            service = AuthService(session)
            user = service.create_user(body.email, body.password, role="victim")
            issued = service.start_session(user)
    except passwords.PasswordPolicyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmailTaken as exc:
        raise HTTPException(status_code=409, detail=(
            "An account with this email already exists. Please log in instead.")) from exc
    except ValueError as exc:  # invalid email: the message is written for the user
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _set_refresh_cookie(response, request, issued.refresh_token)
    return _session_json(issued)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response,
          runtime: Runtime = Depends(runtime_dependency)):
    _check_configured()
    if not ratelimit.allow("login", _client_ip(request), body.email):
        raise HTTPException(status_code=429, detail=TOO_MANY)
    issued: Optional[IssuedSession] = None
    # The failure counter must be committed even though the login fails, so the error is
    # raised only after the transaction is over.
    with runtime.session_factory.begin() as session:
        service = AuthService(session)
        try:
            issued = service.start_session(service.authenticate(body.email, body.password))
        except InvalidCredentials:
            issued = None
    if issued is None:
        raise HTTPException(status_code=401, detail=LOGIN_FAILED)
    _set_refresh_cookie(response, request, issued.refresh_token)
    return _session_json(issued)


@router.post("/refresh")
def refresh(request: Request, response: Response,
            fardnama_refresh: Optional[str] = Cookie(None),
            runtime: Runtime = Depends(runtime_dependency)):
    _check_configured()
    issued: Optional[IssuedSession] = None
    # Reuse detection revokes the token family; that must be committed before answering 401.
    with runtime.session_factory.begin() as session:
        try:
            issued = AuthService(session).rotate(fardnama_refresh or "")
        except InvalidRefreshToken:
            issued = None
    if issued is None:
        _clear_refresh_cookie(response, request)
        raise HTTPException(status_code=401, detail=SESSION_EXPIRED,
                            headers={"set-cookie": response.headers.get("set-cookie", "")})
    _set_refresh_cookie(response, request, issued.refresh_token)
    return _session_json(issued)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response,
           user: CurrentUser = Depends(current_user),
           runtime: Runtime = Depends(runtime_dependency)):
    """End every session of the caller: refresh tokens revoked, access tokens invalidated."""
    with runtime.session_factory.begin() as session:
        row = session.get(UserRow, user.id)
        if row is not None:
            AuthService(session).revoke_all(row)
    _clear_refresh_cookie(response, request)
    response.status_code = 204
    return response


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role}

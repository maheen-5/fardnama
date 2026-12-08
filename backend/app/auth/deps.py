"""FastAPI dependencies: who is calling, and may they see this case?

``current_user``    any logged-in account (Bearer access token). 401 otherwise.
``require_admin``   an admin account. 403 for a logged-in victim.
``owned_case_id``   the case id, if the caller owns the case. A case that does not exist and a
                    case owned by someone else both give 404, so case ids cannot be probed.

The token is checked against the database on every request (the account must still exist and
its ``token_version`` must match), so logout and password resets take effect at once.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException

from app.auth import tokens
from app.database.orm import CaseRow, UserRow
from app.runtime import Runtime, runtime_dependency
from app.services.case_service import normalise_id

AUTH_NOT_CONFIGURED = "Sign-in is not configured on this server."
NOT_AUTHENTICATED = "Please sign in again."
CASE_NOT_FOUND = "Case not found."


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _unauthorised() -> HTTPException:
    return HTTPException(status_code=401, detail=NOT_AUTHENTICATED,
                         headers={"WWW-Authenticate": "Bearer"})


def current_user(
    authorization: Optional[str] = Header(None),
    runtime: Runtime = Depends(runtime_dependency),
) -> CurrentUser:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorised()
    try:
        claims = tokens.decode_access_token(token.strip())
    except tokens.AuthNotConfigured as exc:
        raise HTTPException(status_code=503, detail=AUTH_NOT_CONFIGURED) from exc
    except tokens.TokenError as exc:
        raise _unauthorised() from exc
    with runtime.session_factory() as session:
        user = session.get(UserRow, claims.user_id)
        if (user is None or (user.token_version or 0) != claims.token_version
                or user.role != claims.role):
            raise _unauthorised()
        return CurrentUser(id=user.id, email=user.email, role=user.role)


def require_admin(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="This page is for operators only.")
    return user


def check_case_owner(session, case_id: str, user: CurrentUser) -> str:
    """The canonical case id if ``user`` owns the case; 422 for a malformed id, else 404."""
    try:
        case_id = normalise_id(case_id, "case_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    row = session.get(CaseRow, case_id)
    if row is None or row.owner_id != user.id:
        raise HTTPException(status_code=404, detail=CASE_NOT_FOUND)
    return case_id


def owned_case_id(
    case_id: str,
    user: CurrentUser = Depends(current_user),
    runtime: Runtime = Depends(runtime_dependency),
) -> str:
    with runtime.session_factory() as session:
        return check_case_owner(session, case_id, user)

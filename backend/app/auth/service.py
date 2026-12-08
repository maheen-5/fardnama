"""Account rules: sign-up, login with lockout, refresh-token rotation and logout.

The caller owns the database transaction (``with factory.begin() as session``).

Login       the same ``InvalidCredentials`` for an unknown email, a wrong password and a locked
            account. Unknown emails are checked against a dummy hash so the response time does
            not tell whether an account exists. Five failures lock the account for 15 minutes.
Refresh     every refresh token is single-use. Using it revokes it and issues a new one in the
            same family. Presenting a token that was already used (revoked) means it was copied:
            the whole family is revoked and the user must log in again.
Logout      revokes every refresh token of the user and raises ``token_version``, so access
            tokens issued before stop working at once (logout ends every session of the user).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import passwords, tokens
from app.database.orm import RefreshTokenRow, UserRow

MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
ROLES = ("victim", "admin")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


class InvalidCredentials(Exception):
    """Generic login failure (unknown email, wrong password or locked account)."""


class EmailTaken(Exception):
    """An account with this email already exists."""


class InvalidRefreshToken(Exception):
    """The refresh token is unknown, expired, revoked or was reused."""


@dataclass(frozen=True)
class IssuedSession:
    """What a successful login, sign-up or refresh returns."""

    user: UserRow
    access_token: str
    refresh_token: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(moment: Optional[datetime]) -> Optional[datetime]:
    """SQLite returns naive datetimes; they are stored as UTC."""
    if moment is not None and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def normalise_email(email: str) -> str:
    value = (email or "").strip().lower()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("Please enter a valid email address.")
    return value


class AuthService:
    def __init__(self, session: Session) -> None:
        self._s = session

    # ---- accounts -----------------------------------------------------------------------
    def find_user(self, email: str) -> Optional[UserRow]:
        return self._s.execute(
            select(UserRow).where(UserRow.email == email.strip().lower())
        ).scalar_one_or_none()

    def get_user(self, user_id: str) -> Optional[UserRow]:
        return self._s.get(UserRow, user_id)

    def create_user(self, email: str, password: str, role: str = "victim") -> UserRow:
        """Create an account after checking the policy. Raises ValueError, PasswordPolicyError
        or EmailTaken."""
        if role not in ROLES:
            raise ValueError("role must be victim or admin")
        email = normalise_email(email)
        passwords.check_policy(password, email)
        if self.find_user(email) is not None:
            raise EmailTaken()
        user = UserRow(id=str(uuid.uuid4()), email=email, role=role,
                       password_hash=passwords.hash_password(password),
                       failed_logins=0, token_version=0)
        self._s.add(user)
        try:
            with self._s.begin_nested():
                self._s.flush()
        except IntegrityError as exc:  # a concurrent sign-up with the same email
            raise EmailTaken() from exc
        return user

    def set_password(self, user: UserRow, password: str) -> None:
        passwords.check_policy(password, user.email)
        user.password_hash = passwords.hash_password(password)
        user.failed_logins = 0
        user.locked_until = None
        self.revoke_all(user)

    def admin_exists(self) -> bool:
        return self._s.execute(
            select(UserRow.id).where(UserRow.role == "admin").limit(1)
        ).first() is not None

    # ---- login --------------------------------------------------------------------------
    def authenticate(self, email: str, password: str) -> UserRow:
        try:
            email = normalise_email(email)
        except ValueError:
            passwords.verify_dummy(password or "")
            raise InvalidCredentials() from None
        user = self.find_user(email)
        if user is None:
            passwords.verify_dummy(password or "")
            raise InvalidCredentials()
        now = _now()
        locked_until = _aware(user.locked_until)
        if locked_until is not None and locked_until > now:
            passwords.verify_dummy(password or "")  # same time as a normal attempt
            raise InvalidCredentials()
        if not passwords.verify_password(user.password_hash, password or ""):
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
                user.failed_logins = 0
            self._s.flush()
            raise InvalidCredentials()
        user.failed_logins = 0
        user.locked_until = None
        if passwords.needs_rehash(user.password_hash):
            user.password_hash = passwords.hash_password(password)
        self._s.flush()
        return user

    def start_session(self, user: UserRow, family_id: Optional[str] = None) -> IssuedSession:
        refresh = tokens.new_refresh_token()
        self._s.add(RefreshTokenRow(
            id=str(uuid.uuid4()), user_id=user.id, token_sha256=tokens.refresh_token_hash(refresh),
            family_id=family_id or str(uuid.uuid4()),
            expires_at=_now() + timedelta(seconds=tokens.REFRESH_TTL_SECONDS),
        ))
        self._s.flush()
        access = tokens.issue_access_token(user.id, user.role, user.token_version or 0)
        return IssuedSession(user=user, access_token=access, refresh_token=refresh)

    # ---- refresh and logout -------------------------------------------------------------
    def rotate(self, refresh_token: str) -> IssuedSession:
        """Exchange a refresh token for a new pair. Reuse revokes the whole family."""
        if not refresh_token:
            raise InvalidRefreshToken()
        row = self._s.execute(
            select(RefreshTokenRow).where(
                RefreshTokenRow.token_sha256 == tokens.refresh_token_hash(refresh_token))
        ).scalar_one_or_none()
        if row is None:
            raise InvalidRefreshToken()
        now = _now()
        if row.revoked_at is not None:
            self._revoke_family(row.family_id, now)  # reuse: someone holds a copied token
            raise InvalidRefreshToken()
        if _aware(row.expires_at) <= now:
            row.revoked_at = now
            raise InvalidRefreshToken()
        user = self.get_user(row.user_id)
        if user is None:
            raise InvalidRefreshToken()
        row.revoked_at = now
        self._s.flush()
        return self.start_session(user, family_id=row.family_id)

    def _revoke_family(self, family_id: str, now: datetime) -> None:
        self._s.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.family_id == family_id, RefreshTokenRow.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    def revoke_all(self, user: UserRow) -> None:
        """Log the user out everywhere: revoke refresh tokens, invalidate access tokens."""
        self._s.execute(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.user_id == user.id, RefreshTokenRow.revoked_at.is_(None))
            .values(revoked_at=_now())
        )
        user.token_version = (user.token_version or 0) + 1
        self._s.flush()

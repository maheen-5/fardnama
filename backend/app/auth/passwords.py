"""Password hashing (Argon2id) and the password policy.

Policy: 10 to 128 characters, not one of a small list of very common passwords, and not the
email address itself. The policy is checked at sign-up, by the admin CLI and on password reset.

Passwords are never logged and never returned. Only the Argon2id hash is stored.
"""
from __future__ import annotations

from typing import Optional

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LENGTH = 10
MAX_LENGTH = 128

# A short built-in list of passwords that are long enough to pass the length rule but are still
# among the first ones an attacker tries. Compared case-insensitively.
COMMON_PASSWORDS = frozenset({
    "1234567890", "12345678910", "0123456789", "1111111111", "0000000000", "1234512345",
    "123456789a", "a123456789", "qwertyuiop", "qwerty1234", "qwerty12345", "1q2w3e4r5t",
    "1qaz2wsx3edc", "asdfghjkl1", "zxcvbnm123", "password12", "password123", "password1234",
    "passw0rd12", "p@ssw0rd123", "iloveyou12", "iloveyou123", "welcome123", "letmein123",
    "admin12345", "administrator", "changeme123", "pakistan123", "pakistan1947", "pakistan12",
    "lahore1234", "karachi123", "islamabad123", "abcdefghij", "abcd123456", "football123",
    "superman123", "sunshine123", "princess123", "monkey12345", "dragon12345", "trustno1234",
    "fardnama123", "fardnama1234",
})

# argon2-cffi's defaults follow RFC 9106 (Argon2id, 64 MiB, 3 passes). Tests swap in a cheap
# hasher through ``use_hasher`` so the suite stays fast.
_hasher = PasswordHasher()
_dummy_hash: Optional[str] = None


class PasswordPolicyError(ValueError):
    """The password does not meet the policy. The message is safe to show to the user."""


def check_policy(password: str, email: str = "") -> None:
    if not isinstance(password, str):
        raise PasswordPolicyError("Password must be text.")
    if len(password) < MIN_LENGTH:
        raise PasswordPolicyError(f"Password must be at least {MIN_LENGTH} characters long.")
    if len(password) > MAX_LENGTH:
        raise PasswordPolicyError(f"Password must be at most {MAX_LENGTH} characters long.")
    lowered = password.strip().lower()
    if lowered in COMMON_PASSWORDS:
        raise PasswordPolicyError("This password is too common. Please choose another one.")
    if email and lowered == email.strip().lower():
        raise PasswordPolicyError("Password must not be the same as your email address.")
    if len(set(password)) < 3:
        raise PasswordPolicyError("Password must not repeat the same few characters.")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return False


def verify_dummy(password: str) -> None:
    """Spend the same time as a real check, for unknown emails (no timing enumeration)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _hasher.hash("fardnama-dummy-password-for-timing")
    verify_password(_dummy_hash, password)


def use_hasher(hasher: PasswordHasher) -> None:
    """Replace the hasher (tests use cheap parameters)."""
    global _hasher, _dummy_hash
    _hasher = hasher
    _dummy_hash = None

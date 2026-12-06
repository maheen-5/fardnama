"""Per-case key management and AES-256-GCM encryption (ADR-001 section 8).

Key hierarchy
    master key (KEK)  ->  wraps  ->  one data key (DEK) per case  ->  encrypts  ->  evidence blobs

* KEK: 32 bytes supplied as a Docker secret file (``/run/secrets/fardnama_kek`` or the path in
  ``FARDNAMA_KEK_FILE``). It is never committed, never in the database, never in IPFS, never logged.
* DEK: 32 random bytes per case, never shared between cases. Only the WRAPPED DEK is stored
  (in the key store); the plain DEK exists only in memory while one call runs.
* Wrapping: AES-256-GCM under the KEK. The associated data (AAD) binds the wrapped key to its case
  commitment, so a wrapped key cannot be swapped into another case.
* Blob: ``version(1) || nonce(12) || ciphertext || tag(16)`` with a fresh random 96-bit nonce for
  every encryption. AAD = ``case_commitment(32) || evidence_id(16 UUID bytes) || len(1) || type``
  where type is one of ``OBJECT_TYPES`` (evidence files, OCR text and derived results). A blob
  moved to another case, evidence item or slot fails to decrypt.
* Crypto-shredding: ``shred`` destroys the wrapped DEK. Without it the ciphertext is unreadable.

Limits (stated honestly): encryption happens on the server, so this is not end-to-end encryption;
Python cannot reliably wipe keys from memory; the KEK is a file secret (a KMS/Vault is later work).
"""
from __future__ import annotations

import os
import secrets
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BLOB_VERSION = 1
KEY_LEN = 32
NONCE_LEN = 12
TAG_LEN = 16
MIN_BLOB_LEN = 1 + NONCE_LEN + TAG_LEN
OBJECT_TYPES = (
    "original",
    "copy",
    "ocr_text",
    "classification",
    "forensics",
    "ela_panel",
    "summary",
    "report",
    "severity",
)
KEK_PATH_ENV = "FARDNAMA_KEK_FILE"
DEFAULT_KEK_PATH = "/run/secrets/fardnama_kek"
_WRAP_CONTEXT = b"fardnama-dek-wrap-v1"


class CryptoError(Exception):
    """Base class for all encryption and key errors."""


class KeyConfigError(CryptoError):
    """The master key is missing or malformed."""


class KeyDestroyedError(CryptoError):
    """The case key was never created or has been shredded."""


class DecryptionError(CryptoError):
    """Decryption failed: wrong key, wrong case/item/slot, or the data was altered."""


class MasterKey:
    """The master key (KEK). The value is hidden from ``repr`` and never logged."""

    __slots__ = ("_key",)

    def __init__(self, key: bytes) -> None:
        if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_LEN:
            raise KeyConfigError(f"the master key must be exactly {KEY_LEN} bytes")
        self._key = bytes(key)

    def __repr__(self) -> str:
        return "MasterKey(<hidden>)"

    @classmethod
    def generate(cls) -> "MasterKey":
        """A fresh random key (for development and tests)."""
        return cls(secrets.token_bytes(KEY_LEN))

    @classmethod
    def from_file(cls, path: Optional[str] = None) -> "MasterKey":
        """Load the KEK from a secret file: 32 raw bytes or 64 hexadecimal characters."""
        location = Path(path or os.getenv(KEK_PATH_ENV) or DEFAULT_KEK_PATH)
        try:
            data = location.read_bytes()
        except OSError as exc:
            raise KeyConfigError(f"cannot read the master key file at {location}") from exc
        if len(data) == KEY_LEN:
            return cls(data)
        try:
            return cls(bytes.fromhex(data.strip().decode("ascii")))
        except (ValueError, UnicodeDecodeError) as exc:
            raise KeyConfigError(
                "the master key file must hold 32 raw bytes or 64 hex characters"
            ) from exc

    def _aead(self) -> AESGCM:
        return AESGCM(self._key)


def _seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = secrets.token_bytes(NONCE_LEN)  # fresh random 96-bit nonce for every encryption
    return bytes([BLOB_VERSION]) + nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def _open(key: bytes, blob: bytes, aad: bytes) -> bytes:
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < MIN_BLOB_LEN:
        raise DecryptionError("decryption failed")
    if blob[0] != BLOB_VERSION:
        raise DecryptionError("decryption failed")
    nonce = bytes(blob[1:1 + NONCE_LEN])
    try:
        return AESGCM(key).decrypt(nonce, bytes(blob[1 + NONCE_LEN:]), aad)
    except InvalidTag as exc:  # one generic message: do not reveal why
        raise DecryptionError("decryption failed") from exc


def _check_commitment(case_commitment: bytes) -> None:
    if not isinstance(case_commitment, (bytes, bytearray)) or len(case_commitment) != 32:
        raise ValueError("case_commitment must be 32 bytes")


def build_aad(case_commitment: bytes, evidence_id: str, object_type: str) -> bytes:
    """AAD = case_commitment(32) || evidence_id UUID bytes(16) || len(1) || object_type."""
    _check_commitment(case_commitment)
    if object_type not in OBJECT_TYPES:
        raise ValueError(f"object_type must be one of {OBJECT_TYPES}")
    try:
        item = uuid.UUID(evidence_id).bytes
    except (AttributeError, ValueError, TypeError) as exc:
        raise ValueError("evidence_id must be a valid UUID") from exc
    kind = object_type.encode("ascii")
    return bytes(case_commitment) + item + bytes([len(kind)]) + kind


def wrap_key(kek: MasterKey, dek: bytes, case_commitment: bytes) -> bytes:
    """Wrap a data key under the KEK, bound to the case commitment."""
    _check_commitment(case_commitment)
    return _seal(kek._key, dek, _WRAP_CONTEXT + bytes(case_commitment))


def unwrap_key(kek: MasterKey, wrapped: bytes, case_commitment: bytes) -> bytes:
    """Recover a data key. Raises ``DecryptionError`` for a wrong KEK or a wrong case."""
    _check_commitment(case_commitment)
    dek = _open(kek._key, wrapped, _WRAP_CONTEXT + bytes(case_commitment))
    if len(dek) != KEY_LEN:
        raise DecryptionError("decryption failed")
    return dek


class KeyStore(ABC):
    """Where WRAPPED case keys are kept (a separate table in PostgreSQL in Final-1)."""

    @abstractmethod
    def add(self, case_id: str, wrapped_key: bytes) -> None:
        """Store a wrapped key. Must refuse to overwrite an existing key."""

    @abstractmethod
    def get(self, case_id: str) -> Optional[bytes]:
        """Return the wrapped key, or None if there is none."""

    @abstractmethod
    def delete(self, case_id: str) -> bool:
        """Destroy the wrapped key. Returns False if there was none."""


class InMemoryKeyStore(KeyStore):
    """Key store for tests and local development. Not persistent."""

    def __init__(self) -> None:
        self._keys: dict[str, bytes] = {}

    def add(self, case_id: str, wrapped_key: bytes) -> None:
        if case_id in self._keys:
            raise ValueError("a key already exists for this case")
        self._keys[case_id] = bytes(wrapped_key)

    def get(self, case_id: str) -> Optional[bytes]:
        return self._keys.get(case_id)

    def delete(self, case_id: str) -> bool:
        return self._keys.pop(case_id, None) is not None


def _case_key_id(case_id: str) -> str:
    try:
        return str(uuid.UUID(case_id))
    except (AttributeError, ValueError, TypeError) as exc:
        raise ValueError("case_id must be a valid UUID") from exc


class CaseCrypto:
    """Create case keys and encrypt or decrypt evidence blobs for a case."""

    def __init__(self, kek: MasterKey, key_store: KeyStore) -> None:
        self._kek = kek
        self._store = key_store

    def __repr__(self) -> str:
        return "CaseCrypto(<keys hidden>)"

    def has_key(self, case_id: str) -> bool:
        return self._store.get(_case_key_id(case_id)) is not None

    def provision_case_key(self, case_id: str, case_commitment: bytes) -> None:
        """Create the case's data key (call once, when the case is created).

        The plain key is never returned or stored: only the wrapped key is saved. Refuses to
        overwrite an existing key, because that would make existing evidence unreadable.
        """
        key_id = _case_key_id(case_id)
        _check_commitment(case_commitment)
        if self._store.get(key_id) is not None:
            raise ValueError("this case already has a key")
        self._store.add(key_id, wrap_key(self._kek, secrets.token_bytes(KEY_LEN), case_commitment))

    def _dek(self, case_id: str, case_commitment: bytes) -> bytes:
        wrapped = self._store.get(_case_key_id(case_id))
        if wrapped is None:
            raise KeyDestroyedError("no key for this case (never created, or shredded)")
        return unwrap_key(self._kek, wrapped, case_commitment)

    def encrypt(self, case_id: str, case_commitment: bytes, evidence_id: str,
                object_type: str, plaintext: bytes) -> bytes:
        """Encrypt one evidence object. Returns ``version || nonce || ciphertext || tag``."""
        aad = build_aad(case_commitment, evidence_id, object_type)
        return _seal(self._dek(case_id, case_commitment), plaintext, aad)

    def decrypt(self, case_id: str, case_commitment: bytes, evidence_id: str,
                object_type: str, blob: bytes) -> bytes:
        """Decrypt one evidence object. Raises ``DecryptionError`` if anything does not match."""
        aad = build_aad(case_commitment, evidence_id, object_type)
        return _open(self._dek(case_id, case_commitment), blob, aad)

    def shred(self, case_id: str) -> bool:
        """Crypto-shredding: destroy the wrapped key. The case's ciphertext becomes unreadable."""
        return self._store.delete(_case_key_id(case_id))

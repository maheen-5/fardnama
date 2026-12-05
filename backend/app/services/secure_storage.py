"""Encrypt-then-store and retrieve-then-verify for evidence (ADR-001 sections 4 and 8).

``SecureStorage`` sits in front of any ``StorageBackend`` (``LocalStorage`` today, the private IPFS
backend in Final-1). The backend only ever receives CIPHERTEXT.

Store:    SHA-256 of the plaintext is taken, the plaintext is encrypted with the case key, and the
          ciphertext is saved. The caller records the returned reference and SHA-256 (and, for the
          custody ledger, the hash of what was stored).
Retrieve: the ciphertext is loaded, decrypted (GCM rejects any alteration), and the SHA-256 of the
          plaintext is compared with the recorded hash.
"""
from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass

from app.services.case_crypto import CaseCrypto, CryptoError
from app.services.hashing import sha256_bytes
from app.services.storage import StorageBackend

BLOB_EXTENSION = ".enc"


class IntegrityError(CryptoError):
    """The decrypted bytes do not match the recorded SHA-256."""


@dataclass(frozen=True)
class StoredBlob:
    """What the caller must record after a successful store."""

    ref: str  # storage reference of the CIPHERTEXT (a file name now, a CID in Final-1)
    sha256: str  # SHA-256 of the PLAINTEXT, as lowercase hex
    plaintext_size: int


class SecureStorage:
    def __init__(self, backend: StorageBackend, crypto: CaseCrypto) -> None:
        self._backend = backend
        self._crypto = crypto

    def store(self, case_id: str, case_commitment: bytes, evidence_id: str,
              object_type: str, plaintext: bytes) -> StoredBlob:
        digest = sha256_bytes(bytes(plaintext))
        blob = self._crypto.encrypt(case_id, case_commitment, evidence_id, object_type, plaintext)
        ref = self._backend.save(str(uuid.uuid4()), BLOB_EXTENSION, blob)
        return StoredBlob(ref=ref, sha256=digest, plaintext_size=len(plaintext))

    def retrieve(self, case_id: str, case_commitment: bytes, evidence_id: str,
                 object_type: str, ref: str, expected_sha256: str) -> bytes:
        blob = self._backend.load(ref)
        plaintext = self._crypto.decrypt(case_id, case_commitment, evidence_id, object_type, blob)
        if not secrets.compare_digest(sha256_bytes(plaintext), expected_sha256):
            raise IntegrityError("decrypted evidence does not match its recorded SHA-256")
        return plaintext

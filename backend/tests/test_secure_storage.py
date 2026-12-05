"""Encrypt-then-store and retrieve-then-verify (ADR-001 sections 4 and 8)."""
import secrets
import uuid
from hashlib import sha256

import pytest

from app.services.case_crypto import (
    CaseCrypto,
    DecryptionError,
    InMemoryKeyStore,
    KeyDestroyedError,
    MasterKey,
)
from app.services.secure_storage import IntegrityError, SecureStorage
from app.services.storage import LocalStorage

CASE_A = str(uuid.uuid4())
CASE_B = str(uuid.uuid4())
COMMIT_A = secrets.token_bytes(32)
COMMIT_B = secrets.token_bytes(32)
ITEM = str(uuid.uuid4())
PLAIN = b"%PNG synthetic evidence bytes " * 100


@pytest.fixture()
def env(tmp_path):
    crypto = CaseCrypto(MasterKey.generate(), InMemoryKeyStore())
    crypto.provision_case_key(CASE_A, COMMIT_A)
    crypto.provision_case_key(CASE_B, COMMIT_B)
    backend = LocalStorage(tmp_path)
    return SecureStorage(backend, crypto), crypto, tmp_path


def test_store_returns_the_plaintext_hash_and_a_reference(env):
    secure, _, _ = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    assert stored.sha256 == sha256(PLAIN).hexdigest()
    assert stored.plaintext_size == len(PLAIN)
    assert stored.ref.endswith(".enc")


def test_only_ciphertext_reaches_the_storage_backend(env):
    secure, _, folder = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    on_disk = (folder / stored.ref).read_bytes()
    assert PLAIN not in on_disk and PLAIN[:40] not in on_disk
    assert on_disk[0] == 1 and len(on_disk) == len(PLAIN) + 29


def test_retrieve_returns_the_exact_original_bytes(env):
    secure, _, _ = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    assert secure.retrieve(CASE_A, COMMIT_A, ITEM, "original", stored.ref, stored.sha256) == PLAIN


def test_original_and_copy_are_stored_separately(env):
    secure, _, _ = env
    original = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    working = secure.store(CASE_A, COMMIT_A, ITEM, "copy", PLAIN + b" resized")
    assert original.ref != working.ref and original.sha256 != working.sha256
    assert secure.retrieve(CASE_A, COMMIT_A, ITEM, "copy", working.ref, working.sha256) \
        == PLAIN + b" resized"


def test_altering_the_stored_file_is_detected_on_retrieval(env):
    secure, _, folder = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    path = folder / stored.ref
    blob = bytearray(path.read_bytes())
    blob[30] ^= 0x01  # one flipped bit in the ciphertext
    path.write_bytes(bytes(blob))
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE_A, COMMIT_A, ITEM, "original", stored.ref, stored.sha256)


def test_a_wrong_recorded_hash_is_detected(env):
    secure, _, _ = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(IntegrityError):
        secure.retrieve(CASE_A, COMMIT_A, ITEM, "original", stored.ref,
                        sha256(b"some other file").hexdigest())


def test_swapping_the_original_and_the_copy_is_detected(env):
    secure, _, _ = env
    original = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    working = secure.store(CASE_A, COMMIT_A, ITEM, "copy", b"working copy bytes")
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE_A, COMMIT_A, ITEM, "original", working.ref, working.sha256)
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE_A, COMMIT_A, ITEM, "copy", original.ref, original.sha256)


def test_a_stored_file_cannot_be_read_as_another_case(env):
    secure, _, _ = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(DecryptionError):
        secure.retrieve(CASE_B, COMMIT_B, ITEM, "original", stored.ref, stored.sha256)


def test_after_shredding_the_case_the_file_cannot_be_read(env):
    secure, crypto, folder = env
    stored = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    crypto.shred(CASE_A)
    assert (folder / stored.ref).exists()  # the ciphertext is still there ...
    with pytest.raises(KeyDestroyedError):  # ... but it can never be decrypted again
        secure.retrieve(CASE_A, COMMIT_A, ITEM, "original", stored.ref, stored.sha256)


def test_storing_the_same_plaintext_twice_gives_different_ciphertext_files(env):
    secure, _, folder = env
    first = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    second = secure.store(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    assert first.sha256 == second.sha256 and first.ref != second.ref
    assert (folder / first.ref).read_bytes() != (folder / second.ref).read_bytes()


def test_storing_for_a_case_without_a_key_stores_nothing(env):
    secure, _, folder = env
    with pytest.raises(KeyDestroyedError):
        secure.store(str(uuid.uuid4()), COMMIT_A, ITEM, "original", PLAIN)
    assert list(folder.iterdir()) == []

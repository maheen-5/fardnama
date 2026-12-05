"""Per-case keys and AES-256-GCM encryption (ADR-001 section 8)."""
import secrets
import uuid

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.services.case_crypto import (
    BLOB_VERSION,
    DEFAULT_KEK_PATH,
    KEK_PATH_ENV,
    CaseCrypto,
    DecryptionError,
    InMemoryKeyStore,
    KeyConfigError,
    KeyDestroyedError,
    MasterKey,
    build_aad,
    unwrap_key,
    wrap_key,
)

CASE_A = str(uuid.uuid4())
CASE_B = str(uuid.uuid4())
COMMIT_A = secrets.token_bytes(32)
COMMIT_B = secrets.token_bytes(32)
ITEM = str(uuid.uuid4())
OTHER_ITEM = str(uuid.uuid4())
PLAIN = b"synthetic screenshot bytes " * 40


@pytest.fixture()
def crypto():
    c = CaseCrypto(MasterKey.generate(), InMemoryKeyStore())
    c.provision_case_key(CASE_A, COMMIT_A)
    c.provision_case_key(CASE_B, COMMIT_B)
    return c


# ---- Round trip and blob format ----------

@pytest.mark.parametrize("object_type", ["original", "copy", "ocr_text"])
def test_round_trip_for_every_object_type(crypto, object_type):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, object_type, PLAIN)
    assert crypto.decrypt(CASE_A, COMMIT_A, ITEM, object_type, blob) == PLAIN


def test_empty_and_large_plaintext_round_trip(crypto):
    for data in (b"", secrets.token_bytes(5 * 1024 * 1024)):
        blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", data)
        assert crypto.decrypt(CASE_A, COMMIT_A, ITEM, "original", blob) == data


def test_blob_format_is_version_nonce_ciphertext_tag(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    assert blob[0] == BLOB_VERSION
    assert len(blob) == 1 + 12 + len(PLAIN) + 16
    assert PLAIN not in blob


def test_blob_decrypts_with_an_independent_aes_gcm_implementation(crypto):
    """Check the documented format and AAD without using our own decrypt code."""
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "copy", PLAIN)
    wrapped = crypto._store.get(CASE_A)
    dek = unwrap_key(crypto._kek, wrapped, COMMIT_A)
    aad = COMMIT_A + uuid.UUID(ITEM).bytes + bytes([4]) + b"copy"
    assert AESGCM(dek).decrypt(blob[1:13], blob[13:], aad) == PLAIN


def test_every_encryption_uses_a_fresh_nonce(crypto):
    blobs = [crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN) for _ in range(50)]
    assert len({b[1:13] for b in blobs}) == 50  # nonces never repeat
    assert len(set(blobs)) == 50  # same plaintext, different ciphertexts


# ---- Tampering and binding ----------

@pytest.mark.parametrize("position", ["version", "nonce", "ciphertext", "tag"])
def test_flipping_any_part_of_the_blob_is_detected(crypto, position):
    blob = bytearray(crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN))
    offset = {"version": 0, "nonce": 5, "ciphertext": 20, "tag": len(blob) - 3}[position]
    blob[offset] ^= 0x01
    with pytest.raises(DecryptionError):
        crypto.decrypt(CASE_A, COMMIT_A, ITEM, "original", bytes(blob))


def test_truncated_or_extended_blobs_are_rejected(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    for bad in (blob[:-1], blob + b"\x00", blob[:10], b"", b"\x01"):
        with pytest.raises(DecryptionError):
            crypto.decrypt(CASE_A, COMMIT_A, ITEM, "original", bad)


def test_blob_cannot_be_moved_to_another_evidence_item(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(DecryptionError):
        crypto.decrypt(CASE_A, COMMIT_A, OTHER_ITEM, "original", blob)


def test_blob_cannot_be_moved_to_another_slot(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(DecryptionError):
        crypto.decrypt(CASE_A, COMMIT_A, ITEM, "copy", blob)  # original swapped for copy


def test_blob_from_one_case_cannot_be_opened_as_another_case(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(DecryptionError):
        crypto.decrypt(CASE_B, COMMIT_B, ITEM, "original", blob)


def test_wrong_commitment_for_the_right_case_is_rejected(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(DecryptionError):
        crypto.decrypt(CASE_A, COMMIT_B, ITEM, "original", blob)


def test_decryption_errors_do_not_reveal_the_reason(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    messages = set()
    for args in [(CASE_A, COMMIT_A, OTHER_ITEM, "original"), (CASE_A, COMMIT_A, ITEM, "copy")]:
        with pytest.raises(DecryptionError) as error:
            crypto.decrypt(*args, blob)
        messages.add(str(error.value))
    assert messages == {"decryption failed"}


# ---- Per-case keys and key wrapping ----------

def test_each_case_gets_its_own_independent_key(crypto):
    wrapped_a, wrapped_b = crypto._store.get(CASE_A), crypto._store.get(CASE_B)
    assert wrapped_a != wrapped_b
    dek_a = unwrap_key(crypto._kek, wrapped_a, COMMIT_A)
    dek_b = unwrap_key(crypto._kek, wrapped_b, COMMIT_B)
    assert dek_a != dek_b and len(dek_a) == 32


def test_only_wrapped_keys_are_stored(crypto):
    dek = unwrap_key(crypto._kek, crypto._store.get(CASE_A), COMMIT_A)
    for stored in crypto._store._keys.values():
        assert dek not in stored
        assert len(stored) == 1 + 12 + 32 + 16  # version, nonce, wrapped 32-byte key, tag


def test_wrapped_key_is_bound_to_its_case_commitment(crypto):
    wrapped = crypto._store.get(CASE_A)
    with pytest.raises(DecryptionError):
        unwrap_key(crypto._kek, wrapped, COMMIT_B)


def test_wrapped_key_needs_the_right_master_key(crypto):
    wrapped = crypto._store.get(CASE_A)
    with pytest.raises(DecryptionError):
        unwrap_key(MasterKey.generate(), wrapped, COMMIT_A)


def test_wrap_and_unwrap_round_trip():
    kek, dek = MasterKey.generate(), secrets.token_bytes(32)
    assert unwrap_key(kek, wrap_key(kek, dek, COMMIT_A), COMMIT_A) == dek


def test_provisioning_twice_is_refused_so_existing_evidence_stays_readable(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    with pytest.raises(ValueError):
        crypto.provision_case_key(CASE_A, COMMIT_A)
    assert crypto.decrypt(CASE_A, COMMIT_A, ITEM, "original", blob) == PLAIN


def test_encrypting_for_a_case_without_a_key_fails(crypto):
    with pytest.raises(KeyDestroyedError):
        crypto.encrypt(str(uuid.uuid4()), COMMIT_A, ITEM, "original", PLAIN)


# ---- Crypto-shredding ----------

def test_shredding_makes_existing_ciphertext_unreadable(crypto):
    blob = crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)
    assert crypto.shred(CASE_A) is True
    assert not crypto.has_key(CASE_A)
    with pytest.raises(KeyDestroyedError):
        crypto.decrypt(CASE_A, COMMIT_A, ITEM, "original", blob)
    with pytest.raises(KeyDestroyedError):
        crypto.encrypt(CASE_A, COMMIT_A, ITEM, "original", PLAIN)


def test_shredding_one_case_does_not_affect_another(crypto):
    blob_b = crypto.encrypt(CASE_B, COMMIT_B, ITEM, "original", PLAIN)
    crypto.shred(CASE_A)
    assert crypto.decrypt(CASE_B, COMMIT_B, ITEM, "original", blob_b) == PLAIN


def test_shredding_twice_or_an_unknown_case_returns_false(crypto):
    assert crypto.shred(CASE_A) is True
    assert crypto.shred(CASE_A) is False
    assert crypto.shred(str(uuid.uuid4())) is False


# ---- Input validation ----------

def test_build_aad_layout_and_validation():
    aad = build_aad(COMMIT_A, ITEM, "ocr_text")
    assert aad == COMMIT_A + uuid.UUID(ITEM).bytes + bytes([8]) + b"ocr_text"
    with pytest.raises(ValueError):
        build_aad(COMMIT_A, ITEM, "thumbnail")  # not an allowed object type
    with pytest.raises(ValueError):
        build_aad(COMMIT_A, "not-a-uuid", "original")
    with pytest.raises(ValueError):
        build_aad(b"short", ITEM, "original")


def test_case_id_must_be_a_uuid(crypto):
    with pytest.raises(ValueError):
        crypto.provision_case_key("not-a-uuid", COMMIT_A)


# ---- Master key handling ----------

def test_master_key_must_be_32_bytes():
    for bad in (b"", b"x" * 31, b"x" * 33):
        with pytest.raises(KeyConfigError):
            MasterKey(bad)


def test_master_key_and_crypto_hide_secrets_in_repr(crypto):
    key = secrets.token_bytes(32)
    text = repr(MasterKey(key)) + repr(crypto)
    assert key.hex() not in text and "hidden" in text


def test_master_key_loads_from_a_raw_file(tmp_path):
    key = secrets.token_bytes(32)
    path = tmp_path / "kek"
    path.write_bytes(key)
    assert MasterKey.from_file(str(path))._key == key


def test_master_key_loads_from_a_hex_file_with_whitespace(tmp_path):
    key = secrets.token_bytes(32)
    path = tmp_path / "kek.txt"
    path.write_text(key.hex() + "\r\n")
    assert MasterKey.from_file(str(path))._key == key


def test_master_key_path_can_come_from_the_environment(tmp_path, monkeypatch):
    key = secrets.token_bytes(32)
    path = tmp_path / "kek"
    path.write_bytes(key)
    monkeypatch.setenv(KEK_PATH_ENV, str(path))
    assert MasterKey.from_file()._key == key


@pytest.mark.parametrize(
    "content", [b"", b"too short", b"zz" * 32, b"ab" * 31, b"\xff" * 40]
)
def test_bad_master_key_files_are_rejected(tmp_path, content):
    path = tmp_path / "kek"
    path.write_bytes(content)
    with pytest.raises(KeyConfigError):
        MasterKey.from_file(str(path))


def test_missing_master_key_file_gives_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.delenv(KEK_PATH_ENV, raising=False)
    with pytest.raises(KeyConfigError):
        MasterKey.from_file(str(tmp_path / "does-not-exist"))
    assert DEFAULT_KEK_PATH.endswith("fardnama_kek")

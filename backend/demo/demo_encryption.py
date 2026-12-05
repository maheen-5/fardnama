"""Final-1 demo: per-case encryption of evidence (no server needed).

Run from the backend folder:   python demo/demo_encryption.py

Creates a temporary master key and case keys, stores synthetic evidence ENCRYPTED, then shows that
the stored file is unreadable, that tampering and wrong-case use are detected, and that destroying
the case key (crypto-shredding) makes the evidence permanently unreadable. Only synthetic data is
used. ASCII-only output.
"""
from __future__ import annotations

import pathlib
import secrets
import sys
import tempfile
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.services.case_crypto import (  # noqa: E402
    CaseCrypto,
    DecryptionError,
    InMemoryKeyStore,
    KeyDestroyedError,
    MasterKey,
)
from app.services.secure_storage import IntegrityError, SecureStorage  # noqa: E402
from app.services.storage import LocalStorage  # noqa: E402

failures = 0


def check(label: str, condition: bool) -> None:
    global failures
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}")
    failures += not condition


def raises(error, call) -> bool:
    try:
        call()
    except error:
        return True
    return False


print("=" * 70)
print("FARDNAMA - PER-CASE ENCRYPTION DEMO (synthetic data)")
print("=" * 70)

folder = pathlib.Path(tempfile.mkdtemp(prefix="fardnama_demo_"))
crypto = CaseCrypto(MasterKey.generate(), InMemoryKeyStore())
secure = SecureStorage(LocalStorage(folder), crypto)
case_a, case_b = str(uuid.uuid4()), str(uuid.uuid4())
commit_a, commit_b = secrets.token_bytes(32), secrets.token_bytes(32)
item = str(uuid.uuid4())
evidence = b"SYNTHETIC SCREENSHOT: you will regret this tomorrow"

print("\n[1] Each case gets its own key; only the WRAPPED key is stored")
crypto.provision_case_key(case_a, commit_a)
crypto.provision_case_key(case_b, commit_b)
check("two cases, two different wrapped keys",
      crypto._store.get(case_a) != crypto._store.get(case_b))
check("providing a second key for the same case is refused",
      raises(ValueError, lambda: crypto.provision_case_key(case_a, commit_a)))

print("\n[2] Store evidence: only ciphertext reaches the storage")
stored = secure.store(case_a, commit_a, item, "original", evidence)
on_disk = (folder / stored.ref).read_bytes()
print(f"  plaintext SHA-256 (recorded) : {stored.sha256}")
print(f"  stored file                  : {stored.ref}  ({len(on_disk)} bytes)")
print(f"  first bytes of stored file   : {on_disk[:16].hex()}  (version 01, then the nonce)")
check("the stored file does not contain the plaintext", evidence not in on_disk)
check("same evidence stored again gives a different ciphertext (fresh nonce)",
      (folder / secure.store(case_a, commit_a, item, "original", evidence).ref).read_bytes()
      != on_disk)

print("\n[3] Retrieve: decrypt, then re-check the SHA-256")
got = secure.retrieve(case_a, commit_a, item, "original", stored.ref, stored.sha256)
check("the decrypted bytes equal the original", got == evidence)

print("\n[4] Tampering and misuse are detected")
altered = bytearray(on_disk)
altered[20] ^= 0x01
(folder / stored.ref).write_bytes(bytes(altered))
check("one flipped bit in the stored file is detected",
      raises(DecryptionError, lambda: secure.retrieve(
          case_a, commit_a, item, "original", stored.ref, stored.sha256)))
(folder / stored.ref).write_bytes(on_disk)  # put the genuine file back
check("the file cannot be read as another case",
      raises(DecryptionError, lambda: secure.retrieve(
          case_b, commit_b, item, "original", stored.ref, stored.sha256)))
check("the file cannot be read as the 'copy' slot",
      raises(DecryptionError, lambda: secure.retrieve(
          case_a, commit_a, item, "copy", stored.ref, stored.sha256)))
check("a wrong recorded hash is detected",
      raises(IntegrityError, lambda: secure.retrieve(
          case_a, commit_a, item, "original", stored.ref, "00" * 32)))

print("\n[5] Crypto-shredding: destroy the key, the evidence is gone for good")
crypto.shred(case_a)
check("the ciphertext file still exists", (folder / stored.ref).exists())
check("but it can never be decrypted again",
      raises(KeyDestroyedError, lambda: secure.retrieve(
          case_a, commit_a, item, "original", stored.ref, stored.sha256)))

print("\n" + "=" * 70)
print("RESULT: ALL CHECKS PASSED" if failures == 0 else f"RESULT: {failures} CHECK(S) FAILED")
print("=" * 70)
raise SystemExit(1 if failures else 0)

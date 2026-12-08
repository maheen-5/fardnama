"""Final-1 demo: encrypted evidence on a private IPFS node.

Needs a running Kubo node. With the project's compose file, run it from the deployment folder:
    docker compose up -d ipfs
and point the demo at it (from the backend folder):
    $env:IPFS_API_URL = "http://localhost:5001"   (PowerShell; if the port is published locally)
    python demo/demo_ipfs.py

Shows that only ciphertext reaches IPFS, that the content address (CID) is recorded, that tampering
with the CID is detected, and that unpinning plus crypto-shredding removes the evidence. Only
synthetic data is used. ASCII-only output.
"""
from __future__ import annotations

import pathlib
import secrets
import sys
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.services.case_crypto import (  # noqa: E402
    CaseCrypto,
    DecryptionError,
    InMemoryKeyStore,
    KeyDestroyedError,
    MasterKey,
)
from app.services.ipfs_storage import IpfsError, IpfsStorage  # noqa: E402
from app.services.secure_storage import SecureStorage  # noqa: E402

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
print("FARDNAMA - ENCRYPTED EVIDENCE ON PRIVATE IPFS (synthetic data)")
print("=" * 70)

ipfs = IpfsStorage.from_env()
try:
    print(f"\n[0] IPFS node reachable, Kubo version {ipfs.health()}")
except IpfsError as exc:
    print(f"\n  Cannot reach the IPFS node: {exc}")
    print("  Start it first (docker compose up -d ipfs) and set IPFS_API_URL.")
    raise SystemExit(2)

crypto = CaseCrypto(MasterKey.generate(), InMemoryKeyStore())
secure = SecureStorage(ipfs, crypto)
case, commit, item = str(uuid.uuid4()), secrets.token_bytes(32), str(uuid.uuid4())
crypto.provision_case_key(case, commit)
evidence = b"SYNTHETIC SCREENSHOT: you will regret this tomorrow"

print("\n[1] Store: encrypt first, then add to IPFS")
stored = secure.store(case, commit, item, "original", evidence)
print(f"  plaintext SHA-256 (recorded): {stored.sha256}")
print(f"  CID (recorded)              : {stored.ref}")
on_node = ipfs.load(stored.ref)
check("the CID is pinned on the node", ipfs.exists(stored.ref))
check("the object on the node is ciphertext only (no plaintext in it)", evidence not in on_node)
check("the object starts with blob version 01", on_node[0] == 1)

print("\n[2] Retrieve: IPFS returns the bytes, then decrypt and re-check the SHA-256")
got = secure.retrieve(case, commit, item, "original", stored.ref, stored.sha256)
check("the decrypted bytes equal the original", got == evidence)

print("\n[3] Tampering is detected")
other = secure.store(case, commit, item, "copy", b"a different object")
check("a swapped CID (copy served as original) is detected",
      raises(DecryptionError, lambda: secure.retrieve(
          case, commit, item, "original", other.ref, stored.sha256)))

print("\n[4] Delete = unpin + crypto-shred")
check("unpin removes the pin", ipfs.unpin(stored.ref) is True)
check("the object is no longer pinned", ipfs.exists(stored.ref) is False)
crypto.shred(case)
check("with the key destroyed the evidence can never be decrypted",
      raises(KeyDestroyedError, lambda: secure.retrieve(
          case, commit, item, "original", stored.ref, stored.sha256)))
ipfs.unpin(other.ref)

print("\n" + "=" * 70)
print("RESULT: ALL CHECKS PASSED" if failures == 0 else f"RESULT: {failures} CHECK(S) FAILED")
print("=" * 70)
raise SystemExit(1 if failures else 0)

"""Final-1 demo: selective disclosure of one evidence item (no server needed).

Run from the backend folder:   python demo/demo_disclosure.py

Builds a small case with two evidence items, records the case root in an append-only history,
then discloses ONE item with Merkle proofs and verifies it. It also shows what happens when the
package, the file or the history is tampered with. Only synthetic data is used. ASCII-only output.
"""
from __future__ import annotations

import copy
import pathlib
import sys
import uuid
from hashlib import sha256

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.models.ledger import CustodyEvent, compute_entry_hash  # noqa: E402
from app.services.disclosure import build_disclosure, verify_disclosure  # noqa: E402
from app.services.merkle import (  # noqa: E402
    case_commitment,
    entry_hashes_from_events,
    new_case_salt,
)
from app.services.root_history import RootHistory  # noqa: E402

failures = 0


def check(label: str, condition: bool) -> None:
    global failures
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}")
    failures += not condition


def H(data: bytes) -> bytes:
    return sha256(data).digest()


events: list[CustodyEvent] = []
prev: dict[str, bytes] = {}
clock = [1_700_000_000_000]


def add(evidence_id: str, stage: str, output: bytes) -> None:
    before = prev.get(evidence_id, bytes(32))
    clock[0] += 1000
    entry = compute_entry_hash(before, stage, output, clock[0])
    events.append(CustodyEvent(
        evidence_id=evidence_id, stage=stage, output_hash=output.hex(), timestamp_ms=clock[0],
        prev_entry_hash=before.hex(), entry_hash=entry.hex(), case_seq=len(events) + 1,
    ))
    prev[evidence_id] = entry


FILE_1 = b"synthetic screenshot one"
FILE_2 = b"synthetic screenshot two"

print("=" * 70)
print("FARDNAMA - SELECTIVE DISCLOSURE DEMO (synthetic data)")
print("=" * 70)

print("\n[1] A case with two evidence items (events interleaved)")
salt = new_case_salt()
commitment = case_commitment(uuid.uuid4().bytes, salt)
history = RootHistory(salt)
for stage, out1, out2 in [("INGEST", H(FILE_1), H(FILE_2)), ("COPY", H(b"c1"), H(b"c2")),
                          ("OCR", H(b"ocr1"), H(b"ocr2"))]:
    add("item-1", stage, out1)
    add("item-2", stage, out2)
    history.append_from_entries(entry_hashes_from_events(events), clock[0])
print(f"  custody events in the case : {len(events)}")
print(f"  root history entries       : {len(history)} (one per processing round)")
print(f"  latest case root           : {history.latest().root.hex()}")
check("history is consistent with the current events", history.check_against_events(
    entry_hashes_from_events(events)))
history.record_anchor(len(history) - 1, "0xdemo-tx-hash", 12)

print("\n[2] Disclose ONLY item-1 with Merkle proofs")
package = build_disclosure(salt, commitment, events, "item-1",
                           anchor={"tx_hash": "0xdemo-tx-hash", "block_number": 12})
print(f"  events in the package      : {len(package['events'])} (item-2's events are not included)")
print(f"  proof length of first event: {len(package['events'][0]['proof'])} sibling hashes")
text = str(package)
check("nothing about item-2 appears in the package",
      "item-2" not in text and all(e.entry_hash not in text
                                   for e in events if e.evidence_id == "item-2"))

print("\n[3] The verifier checks the package")
latest_root = history.latest().root
result = verify_disclosure(package, anchor_check=lambda c, r: c == commitment and r == latest_root,
                           file_bytes=FILE_1)
check("custody chain and Merkle proofs are consistent", result.consistent)
check("the root was anchored for this case commitment", result.anchored is True)
check("the verifier's copy of the file matches the INGEST hash", result.file_matches is True)
check("overall result is OK", result.ok)

print("\n[4] Tampering is caught")
forged = copy.deepcopy(package)
forged["events"][1]["output_hash"] = H(b"forged copy").hex()
check("altering a custody event is detected", not verify_disclosure(forged).consistent)
forged = copy.deepcopy(package)
forged["events"][0]["proof"][0]["sibling"] = "00" * 32
check("altering a Merkle proof is detected", not verify_disclosure(forged).consistent)
check("a modified file does not match", verify_disclosure(package, file_bytes=FILE_1 + b"!")
      .file_matches is False)
rewritten = entry_hashes_from_events(events)
rewritten[1] = H(b"rewritten history")
check("rewriting an old event breaks the root history",
      not history.check_against_events(rewritten))

print("\n" + "=" * 70)
print("RESULT: ALL CHECKS PASSED" if failures == 0 else f"RESULT: {failures} CHECK(S) FAILED")
print("=" * 70)
raise SystemExit(1 if failures else 0)

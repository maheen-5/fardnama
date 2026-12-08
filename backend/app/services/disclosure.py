"""Selective disclosure of ONE evidence item with Merkle proofs (ADR-001 sections 5, 6, 9).

A disclosure package lets a victim prove to a verifier (NCCIA, a court) that one evidence item was
recorded in a case whose Merkle root was anchored on-chain, without revealing any other item.

The package contains: the item's own custody events (each with its Merkle proof), the case salt,
the case commitment, the case root and, optionally, the anchoring transaction. The verifier learns
nothing about other items except opaque sibling hashes.

Verification (``verify_disclosure``) checks, in order:
  1. the package is well formed;
  2. the item's custody chain starts at INGEST from the all-zero genesis and every entry hash and
     link is correct (``app.models.ledger.verify_chain``);
  3. every event's entry hash is a leaf of the tree with the stated root (Merkle proofs);
  4. optionally, the root was anchored for the case commitment (``anchor_check``, e.g. the
     Blockchain Gateway's ``verify``);
  5. optionally, a file given by the verifier hashes to the INGEST ``output_hash``.

``verify_disclosure`` never raises on bad input: a verifier can call it on untrusted data.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Callable, Optional, Sequence

from app.models.ledger import CustodyEvent, verify_chain
from app.services.merkle import (
    entry_hashes_from_events,
    merkle_proof,
    merkle_root,
    proof_from_json,
    proof_to_json,
    verify_proof,
)

PACKAGE_VERSION = 1

AnchorCheck = Callable[[bytes, bytes], bool]  # (case_commitment, case_root) -> was it anchored?


@dataclass
class DisclosureResult:
    """Outcome of verifying a disclosure package."""

    consistent: bool = False  # chain, proofs and structure all check out
    anchored: Optional[bool] = None  # None = no anchor check was supplied
    file_matches: Optional[bool] = None  # None = no file was supplied
    reasons: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True only if consistent and no supplied optional check failed."""
        return self.consistent and self.anchored is not False and self.file_matches is not False


def _event_to_dict(event: CustodyEvent, proof) -> dict:
    return {
        "case_seq": event.case_seq,
        "stage": event.stage,
        "output_hash": event.output_hash,
        "timestamp_ms": event.timestamp_ms,
        "prev_entry_hash": event.prev_entry_hash,
        "entry_hash": event.entry_hash,
        "proof": proof_to_json(proof),
    }


def build_disclosure(
    case_salt: bytes,
    case_commitment: bytes,
    case_events: Sequence[CustodyEvent],
    evidence_id: str,
    anchor: Optional[dict] = None,
) -> dict:
    """Build a JSON-serialisable disclosure package for one evidence item.

    ``case_events`` are ALL custody events of the case (every item); only ``evidence_id``'s events
    and their proofs go into the package. ``anchor`` is optional anchoring information, e.g.
    ``{"tx_hash": "0x...", "block_number": 12, "index": 0}``.

    Raises ``ValueError`` if the item is unknown or its custody chain is already broken.
    """
    if len(case_commitment) != 32:
        raise ValueError("case_commitment must be 32 bytes")
    ordered = sorted(case_events, key=lambda event: event.case_seq)
    item_positions = [i for i, e in enumerate(ordered) if e.evidence_id == evidence_id]
    if not item_positions:
        raise ValueError("evidence item has no custody events in this case")
    item_events = [ordered[i] for i in item_positions]
    if not verify_chain(item_events):
        raise ValueError("the item's custody chain does not verify; refusing to disclose it")

    entries = entry_hashes_from_events(ordered)
    root = merkle_root(case_salt, entries)
    return {
        "version": PACKAGE_VERSION,
        "case_commitment": case_commitment.hex(),
        "case_salt": case_salt.hex(),
        "case_root": root.hex(),
        "evidence_id": evidence_id,
        "anchor": dict(anchor) if anchor else None,
        "events": [
            _event_to_dict(ordered[i], merkle_proof(case_salt, entries, i)) for i in item_positions
        ],
    }


def disclosure_to_json(package: dict) -> str:
    """Stable JSON text for sharing the package."""
    return json.dumps(package, sort_keys=True, indent=2)


def disclosure_from_json(text: str) -> dict:
    return json.loads(text)


def _fail(result: DisclosureResult, reason: str) -> DisclosureResult:
    result.consistent = False
    result.reasons.append(reason)
    return result


def verify_disclosure(
    package: dict,
    anchor_check: Optional[AnchorCheck] = None,
    file_bytes: Optional[bytes] = None,
) -> DisclosureResult:
    """Verify a disclosure package. See the module docstring for the checks performed."""
    result = DisclosureResult()
    try:
        if not isinstance(package, dict) or package.get("version") != PACKAGE_VERSION:
            return _fail(result, "unsupported or missing package version")
        salt = bytes.fromhex(package["case_salt"])
        commitment = bytes.fromhex(package["case_commitment"])
        root = bytes.fromhex(package["case_root"])
        evidence_id = package["evidence_id"]
        raw_events = package["events"]
        if len(salt) != 32 or len(commitment) != 32 or len(root) != 32:
            return _fail(result, "salt, commitment and root must each be 32 bytes")
        if not isinstance(raw_events, list) or not raw_events:
            return _fail(result, "package contains no custody events")

        events = [
            CustodyEvent(
                evidence_id=evidence_id,
                stage=item["stage"],
                output_hash=item["output_hash"],
                timestamp_ms=item["timestamp_ms"],
                prev_entry_hash=item["prev_entry_hash"],
                entry_hash=item["entry_hash"],
                case_seq=item["case_seq"],
            )
            for item in raw_events
        ]
        if events[0].stage != "INGEST":
            return _fail(result, "the custody chain must start with INGEST")
        if not verify_chain(events):
            return _fail(result, "custody chain is broken or altered")

        for event, item in zip(events, raw_events):
            proof = proof_from_json(item["proof"])
            if not verify_proof(salt, bytes.fromhex(event.entry_hash), proof, root):
                return _fail(result, f"Merkle proof failed for case_seq {event.case_seq}")
    except (KeyError, TypeError, ValueError, AttributeError):
        return _fail(result, "package is malformed")

    result.consistent = True

    if anchor_check is not None:
        try:
            result.anchored = bool(anchor_check(commitment, root))
        except Exception:  # an unreachable chain must not look like a pass
            result.anchored = False
            result.reasons.append("anchor check could not be completed")
        if result.anchored is False and "anchor check could not be completed" not in result.reasons:
            result.reasons.append("root was not anchored for this case commitment")

    if file_bytes is not None:
        ingest_output = bytes.fromhex(events[0].output_hash)
        result.file_matches = sha256(file_bytes).digest() == ingest_output
        if not result.file_matches:
            result.reasons.append("the supplied file does not match the INGEST hash")

    return result

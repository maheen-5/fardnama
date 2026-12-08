"""Per-case salted Merkle tree with proofs (ADR-001 section 6).

Notation: H = SHA-256, || = byte concatenation.

    leaf_i = H(0x00 || case_salt || entry_i)     entry_i = custody entry hash (32 bytes)
    node   = H(0x01 || left || right)

* Leaves are ordered by ``case_seq``; nodes are paired left to right at each level.
* An unpaired last node is PROMOTED unchanged to the next level. It is never duplicated, so
  ``[a, b, c]`` and ``[a, b, c, c]`` can never share a root.
* One leaf: the root is the leaf. Zero leaves: there is no root (nothing is anchored), so
  an empty tree raises ``ValueError``.
* A proof is an ordered list of ``(sibling_hash, side)`` pairs from leaf to root. ``side`` says
  where the sibling sits relative to the running hash ("left" or "right"). A promoted node has
  no sibling at that level, so that level adds nothing to the proof. A proof has O(log n)
  entries; building the tree is O(n). ``n`` is the number of events in ONE case.

The salt is per case, so the same entry in two cases gives unrelated leaves (case isolation).
"""
from __future__ import annotations

import secrets
from hashlib import sha256
from typing import Sequence

HASH_LEN = 32
LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"
LEFT = "left"
RIGHT = "right"

Proof = list[tuple[bytes, str]]


def _check_hash(value: bytes, name: str) -> None:
    if not isinstance(value, (bytes, bytearray)) or len(value) != HASH_LEN:
        raise ValueError(f"{name} must be {HASH_LEN} bytes")


def new_case_salt() -> bytes:
    """32 random bytes from the operating system's CSPRNG (generated when a case is created)."""
    return secrets.token_bytes(HASH_LEN)


def case_commitment(case_id_bytes: bytes, case_salt: bytes) -> bytes:
    """caseCommitment = H(case_id_bytes || case_salt): the only case identifier put on-chain.

    ``case_id_bytes`` is the 16-byte UUID (``uuid.UUID(...).bytes``).
    """
    if len(case_id_bytes) != 16:
        raise ValueError("case_id_bytes must be the 16-byte UUID")
    _check_hash(case_salt, "case_salt")
    return sha256(case_id_bytes + case_salt).digest()


def leaf_hash(case_salt: bytes, entry_hash: bytes) -> bytes:
    """leaf = H(0x00 || case_salt || entry)."""
    _check_hash(case_salt, "case_salt")
    _check_hash(entry_hash, "entry_hash")
    return sha256(LEAF_PREFIX + bytes(case_salt) + bytes(entry_hash)).digest()


def node_hash(left: bytes, right: bytes) -> bytes:
    """node = H(0x01 || left || right)."""
    _check_hash(left, "left")
    _check_hash(right, "right")
    return sha256(NODE_PREFIX + bytes(left) + bytes(right)).digest()


def _levels(case_salt: bytes, entry_hashes: Sequence[bytes]) -> list[list[bytes]]:
    """Build every level of the tree, from the leaves (level 0) up to the root."""
    if len(entry_hashes) == 0:
        raise ValueError(
            "A Merkle tree needs at least one leaf; nothing is anchored for an empty case"
        )
    level = [leaf_hash(case_salt, entry) for entry in entry_hashes]
    levels = [level]
    while len(level) > 1:
        nxt = [node_hash(level[i], level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2 == 1:
            nxt.append(level[-1])  # unpaired last node is promoted unchanged
        levels.append(nxt)
        level = nxt
    return levels


def merkle_root(case_salt: bytes, entry_hashes: Sequence[bytes]) -> bytes:
    """Root over the custody entry hashes of one case, in ``case_seq`` order."""
    return _levels(case_salt, entry_hashes)[-1][0]


def merkle_proof(case_salt: bytes, entry_hashes: Sequence[bytes], index: int) -> Proof:
    """Proof that ``entry_hashes[index]`` is a leaf of the tree (O(log n) siblings)."""
    levels = _levels(case_salt, entry_hashes)
    if not 0 <= index < len(entry_hashes):
        raise IndexError("leaf index out of range")
    proof: Proof = []
    position = index
    for level in levels[:-1]:
        if position % 2 == 0:
            if position + 1 < len(level):
                proof.append((level[position + 1], RIGHT))
            # else: this node is promoted, so there is no sibling at this level
        else:
            proof.append((level[position - 1], LEFT))
        position //= 2
    return proof


def verify_proof(case_salt: bytes, entry_hash: bytes, proof: Proof, expected_root: bytes) -> bool:
    """Recompute the root from one entry and its siblings and compare with ``expected_root``.

    Returns False (never raises) for a malformed proof, so it is safe to call on untrusted input.
    """
    try:
        current = leaf_hash(case_salt, entry_hash)
        for sibling, side in proof:
            if side == LEFT:
                current = node_hash(sibling, current)
            elif side == RIGHT:
                current = node_hash(current, sibling)
            else:
                return False
        _check_hash(expected_root, "expected_root")
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(current, bytes(expected_root))


def proof_to_json(proof: Proof) -> list[dict]:
    """JSON-friendly form of a proof, for a selective-disclosure package."""
    return [{"sibling": sibling.hex(), "side": side} for sibling, side in proof]


def proof_from_json(items: list[dict]) -> Proof:
    """Inverse of :func:`proof_to_json`."""
    return [(bytes.fromhex(item["sibling"]), item["side"]) for item in items]


def entry_hashes_from_events(events) -> list[bytes]:
    """Custody entry hashes as bytes, ordered by ``case_seq`` (the leaf order of the tree).

    ``events`` are ``app.models.ledger.CustodyEvent`` objects of ONE case.
    """
    ordered = sorted(events, key=lambda event: event.case_seq)
    return [bytes.fromhex(event.entry_hash) for event in ordered]

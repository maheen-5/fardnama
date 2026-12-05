"""Tests for the ADR-001 section 6 Merkle tree: salted leaves, 0x00/0x01 prefixes, proofs."""
import uuid
from hashlib import sha256

import pytest

from app.models.ledger import CustodyEvent, compute_entry_hash
from app.services.merkle import (
    case_commitment,
    entry_hashes_from_events,
    leaf_hash,
    merkle_proof,
    merkle_root,
    new_case_salt,
    node_hash,
    proof_from_json,
    proof_to_json,
    verify_proof,
)

SALT = bytes(range(32))
OTHER_SALT = bytes(range(1, 33))


def H(data: bytes) -> bytes:
    return sha256(data).digest()


def entries(n: int) -> list[bytes]:
    return [H(f"entry-{i}".encode()) for i in range(n)]


# ---- Construction rules (known-answer tests, computed independently) -----------------------

def test_merkle_tree_single_leaf():
    entry = entries(1)[0]
    # one leaf: the root IS the leaf, H(0x00 || salt || entry)
    assert merkle_root(SALT, [entry]) == H(b"\x00" + SALT + entry)


def test_merkle_expected_root_for_two_leaves():
    a, b = entries(2)
    leaf_a = H(b"\x00" + SALT + a)
    leaf_b = H(b"\x00" + SALT + b)
    assert merkle_root(SALT, [a, b]) == H(b"\x01" + leaf_a + leaf_b)


def test_merkle_tree_odd_number_of_leaves():
    a, b, c = entries(3)
    la, lb, lc = (H(b"\x00" + SALT + x) for x in (a, b, c))
    # the unpaired third leaf is promoted unchanged, then paired with node(a, b)
    expected = H(b"\x01" + H(b"\x01" + la + lb) + lc)
    assert merkle_root(SALT, [a, b, c]) == expected


def test_merkle_odd_node_is_not_duplicated():
    a, b, c = entries(3)
    assert merkle_root(SALT, [a, b, c]) != merkle_root(SALT, [a, b, c, c])


def test_merkle_empty_tree_has_no_root():
    with pytest.raises(ValueError):
        merkle_root(SALT, [])


def test_leaf_and_node_prefixes_separate_the_domains():
    a, b = entries(2)
    # same 64 input bytes, different prefix: a leaf can never be confused with an internal node
    assert leaf_hash(a, b) != node_hash(a, b)


# ---- Tamper evidence and ordering ------------------------------------------------------------

def test_merkle_root_changes_on_tamper():
    a, b, c = entries(3)
    assert merkle_root(SALT, [a, b, c]) != merkle_root(SALT, [a, H(b"x"), c])


def test_merkle_tamper_detected_at_every_position():
    leaves = entries(7)
    original = merkle_root(SALT, leaves)
    for i in range(len(leaves)):
        altered = list(leaves)
        altered[i] = H(b"tampered")
        assert merkle_root(SALT, altered) != original, f"tamper at leaf {i} not detected"


def test_merkle_root_depends_on_order():
    a, b = entries(2)
    assert merkle_root(SALT, [a, b]) != merkle_root(SALT, [b, a])


def test_root_history_grows_and_changes():
    leaves = entries(5)
    roots = [merkle_root(SALT, leaves[: k + 1]) for k in range(len(leaves))]
    assert len(set(roots)) == len(roots)  # every new event gives a new root


# ---- Case isolation (per-case salt) ------------------------------------------------------------

def test_same_entry_in_two_cases_yields_unlinkable_leaves():
    entry = entries(1)[0]
    assert leaf_hash(SALT, entry) != leaf_hash(OTHER_SALT, entry)
    assert merkle_root(SALT, [entry]) != merkle_root(OTHER_SALT, [entry])


def test_same_entries_in_two_cases_yield_different_roots():
    leaves = entries(4)
    assert merkle_root(SALT, leaves) != merkle_root(OTHER_SALT, leaves)


def test_new_case_salt_is_32_random_bytes():
    first, second = new_case_salt(), new_case_salt()
    assert len(first) == 32 and len(second) == 32
    assert first != second


def test_case_commitment_known_answer():
    case_id = uuid.UUID("12345678-1234-5678-1234-567812345678")
    assert case_commitment(case_id.bytes, SALT) == H(case_id.bytes + SALT)
    assert case_commitment(case_id.bytes, SALT) != case_commitment(case_id.bytes, OTHER_SALT)


# ---- Proofs and selective disclosure -----------------------------------------------------------

@pytest.mark.parametrize("n", range(1, 11))
def test_every_leaf_proof_verifies(n):
    leaves = entries(n)
    root = merkle_root(SALT, leaves)
    for i, entry in enumerate(leaves):
        proof = merkle_proof(SALT, leaves, i)
        assert verify_proof(SALT, entry, proof, root), f"n={n}, leaf {i}"


def test_proof_length_is_logarithmic():
    assert len(merkle_proof(SALT, entries(8), 3)) == 3
    assert len(merkle_proof(SALT, entries(1), 0)) == 0
    # the promoted fifth leaf of a five-leaf tree has only one sibling (at the top)
    assert len(merkle_proof(SALT, entries(5), 4)) == 1


def test_proof_rejects_a_different_entry():
    leaves = entries(6)
    root = merkle_root(SALT, leaves)
    proof = merkle_proof(SALT, leaves, 2)
    assert not verify_proof(SALT, H(b"another item"), proof, root)


def test_proof_rejects_a_tampered_sibling():
    leaves = entries(6)
    root = merkle_root(SALT, leaves)
    proof = merkle_proof(SALT, leaves, 2)
    sibling, side = proof[0]
    bad = [(H(sibling), side)] + proof[1:]
    assert not verify_proof(SALT, leaves[2], bad, root)


def test_proof_rejects_a_flipped_side():
    leaves = entries(6)
    root = merkle_root(SALT, leaves)
    proof = merkle_proof(SALT, leaves, 2)
    sibling, side = proof[0]
    flipped = [(sibling, "left" if side == "right" else "right")] + proof[1:]
    assert not verify_proof(SALT, leaves[2], flipped, root)


def test_proof_rejects_a_wrong_root_or_wrong_salt():
    leaves = entries(6)
    root = merkle_root(SALT, leaves)
    proof = merkle_proof(SALT, leaves, 2)
    assert not verify_proof(SALT, leaves[2], proof, H(b"not the root"))
    assert not verify_proof(OTHER_SALT, leaves[2], proof, root)


def test_verify_proof_never_raises_on_malformed_input():
    leaves = entries(4)
    root = merkle_root(SALT, leaves)
    assert not verify_proof(SALT, leaves[0], [(b"short", "left")], root)
    assert not verify_proof(SALT, leaves[0], [(H(b"x"), "up")], root)
    assert not verify_proof(SALT, leaves[0], [], b"short-root")


def test_old_leaf_still_provable_after_the_case_grows():
    leaves = entries(3)
    old_root = merkle_root(SALT, leaves)
    leaves.append(H(b"a later event"))
    new_root = merkle_root(SALT, leaves)
    assert new_root != old_root
    # the first leaf verifies against the new root with a new proof (the leaf list only grows)
    assert verify_proof(SALT, leaves[0], merkle_proof(SALT, leaves, 0), new_root)


def test_proof_json_round_trip():
    leaves = entries(7)
    root = merkle_root(SALT, leaves)
    proof = merkle_proof(SALT, leaves, 5)
    restored = proof_from_json(proof_to_json(proof))
    assert restored == proof
    assert verify_proof(SALT, leaves[5], restored, root)


def test_proof_index_out_of_range():
    with pytest.raises(IndexError):
        merkle_proof(SALT, entries(3), 3)


def test_inputs_must_be_32_bytes():
    with pytest.raises(ValueError):
        leaf_hash(b"short", entries(1)[0])
    with pytest.raises(ValueError):
        leaf_hash(SALT, b"short")
    with pytest.raises(ValueError):
        merkle_root(SALT, [b"short"])


# ---- Link to the custody ledger -----------------------------------------------------------------

def _chain(stages: list[str]) -> list[CustodyEvent]:
    events, prev = [], bytes(32)
    for seq, stage in enumerate(stages, start=1):
        output = H(f"{stage}-output".encode())
        entry = compute_entry_hash(prev, stage, output, 1_700_000_000_000 + seq)
        events.append(CustodyEvent(
            evidence_id=str(uuid.uuid4()), stage=stage, output_hash=output.hex(),
            timestamp_ms=1_700_000_000_000 + seq, prev_entry_hash=prev.hex(),
            entry_hash=entry.hex(), case_seq=seq,
        ))
        prev = entry
    return events


def test_root_from_custody_events_is_ordered_by_case_seq():
    events = _chain(["INGEST", "COPY", "STORE", "OCR", "FORENSICS"])
    ordered = entry_hashes_from_events(events)
    shuffled = entry_hashes_from_events(list(reversed(events)))
    assert ordered == shuffled
    assert merkle_root(SALT, ordered) == merkle_root(SALT, shuffled)


def test_altering_a_custody_event_changes_the_case_root():
    events = _chain(["INGEST", "COPY", "STORE", "OCR"])
    before = merkle_root(SALT, entry_hashes_from_events(events))
    events[1].entry_hash = H(b"forged entry").hex()
    after = merkle_root(SALT, entry_hashes_from_events(events))
    assert before != after

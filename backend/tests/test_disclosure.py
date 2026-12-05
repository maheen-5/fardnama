"""Selective disclosure of one evidence item (ADR-001 sections 5, 6, 9)."""
import copy
import json
import uuid
from hashlib import sha256

import pytest

from app.models.ledger import CustodyEvent, compute_entry_hash
from app.services.disclosure import (
    build_disclosure,
    disclosure_from_json,
    disclosure_to_json,
    verify_disclosure,
)
from app.services.merkle import case_commitment, new_case_salt

SALT = bytes(range(32))
CASE_ID = uuid.UUID("12345678-1234-5678-1234-567812345678")
COMMITMENT = case_commitment(CASE_ID.bytes, SALT)
FILE_A = b"screenshot A original bytes"
FILE_B = b"screenshot B original bytes"


def H(data: bytes) -> bytes:
    return sha256(data).digest()


class Case:
    """A small case with two evidence items whose events are interleaved by case_seq."""

    def __init__(self):
        self.events: list[CustodyEvent] = []
        self._prev: dict[str, bytes] = {}
        self._seq = 0
        self._ts = 1_700_000_000_000

    def add(self, evidence_id: str, stage: str, output: bytes) -> CustodyEvent:
        prev = self._prev.get(evidence_id, bytes(32))
        self._seq += 1
        self._ts += 1000
        entry = compute_entry_hash(prev, stage, output, self._ts)
        event = CustodyEvent(
            evidence_id=evidence_id, stage=stage, output_hash=output.hex(),
            timestamp_ms=self._ts, prev_entry_hash=prev.hex(), entry_hash=entry.hex(),
            case_seq=self._seq,
        )
        self._prev[evidence_id] = entry
        self.events.append(event)
        return event


@pytest.fixture()
def case():
    c = Case()
    c.add("item-A", "INGEST", H(FILE_A))
    c.add("item-B", "INGEST", H(FILE_B))
    c.add("item-A", "COPY", H(b"copy A"))
    c.add("item-B", "COPY", H(b"copy B"))
    c.add("item-A", "OCR", H(b"ocr text A"))
    c.add("item-B", "OCR", H(b"ocr text B"))
    c.add("item-A", "FORENSICS", H(b"forensics A"))
    return c


@pytest.fixture()
def package_a(case):
    return build_disclosure(SALT, COMMITMENT, case.events, "item-A",
                            anchor={"tx_hash": "0xabc", "block_number": 7, "index": 0})


# ---- Happy path ----------

def test_each_item_in_a_case_can_be_disclosed_and_verified(case):
    for evidence_id in ("item-A", "item-B"):
        package = build_disclosure(SALT, COMMITMENT, case.events, evidence_id)
        result = verify_disclosure(package)
        assert result.consistent and result.ok, result.reasons


def test_package_contains_only_the_items_own_events(case, package_a):
    stages = [e["stage"] for e in package_a["events"]]
    assert stages == ["INGEST", "COPY", "OCR", "FORENSICS"]
    assert len(package_a["events"]) == 4  # item-B's three events are not included


def test_package_survives_json_round_trip(package_a):
    text = disclosure_to_json(package_a)
    assert verify_disclosure(disclosure_from_json(text)).ok


def test_package_reveals_nothing_about_the_other_item(case, package_a):
    text = json.dumps(package_a)
    for event in case.events:
        if event.evidence_id == "item-B":
            assert event.entry_hash not in text
            assert event.output_hash not in text
    assert "item-B" not in text
    assert H(FILE_B).hex() not in text


def test_package_contains_the_fields_the_adr_requires(package_a):
    for key in ("case_commitment", "case_salt", "case_root", "evidence_id", "anchor", "events"):
        assert key in package_a
    assert package_a["case_commitment"] == COMMITMENT.hex()
    assert all("proof" in e and "entry_hash" in e for e in package_a["events"])


# ---- Tampering is detected ----------

@pytest.mark.parametrize("field,value", [
    ("stage", "OCR"),
    ("output_hash", "00" * 32),
    ("timestamp_ms", 1),
    ("entry_hash", "11" * 32),
    ("prev_entry_hash", "22" * 32),
])
def test_altering_any_event_field_is_detected(package_a, field, value):
    bad = copy.deepcopy(package_a)
    bad["events"][1][field] = value
    result = verify_disclosure(bad)
    assert not result.consistent and not result.ok


def test_altering_a_proof_sibling_is_detected(package_a):
    bad = copy.deepcopy(package_a)
    bad["events"][0]["proof"][0]["sibling"] = "00" * 32
    assert not verify_disclosure(bad).consistent


def test_altering_the_case_root_is_detected(package_a):
    bad = copy.deepcopy(package_a)
    bad["case_root"] = "00" * 31 + "01"
    assert not verify_disclosure(bad).consistent


def test_a_wrong_case_salt_is_detected(package_a):
    bad = copy.deepcopy(package_a)
    bad["case_salt"] = new_case_salt().hex()
    assert not verify_disclosure(bad).consistent


def test_dropping_the_ingest_event_is_detected(package_a):
    bad = copy.deepcopy(package_a)
    bad["events"] = bad["events"][1:]
    result = verify_disclosure(bad)
    assert not result.consistent
    assert any("INGEST" in reason for reason in result.reasons)


def test_reordering_events_is_detected(package_a):
    bad = copy.deepcopy(package_a)
    bad["events"][1], bad["events"][2] = bad["events"][2], bad["events"][1]
    assert not verify_disclosure(bad).consistent


def test_an_event_from_the_other_item_cannot_be_swapped_in(case, package_a):
    other = build_disclosure(SALT, COMMITMENT, case.events, "item-B")
    bad = copy.deepcopy(package_a)
    bad["events"][1] = other["events"][1]
    assert not verify_disclosure(bad).consistent


# ---- Optional checks: anchor and file ----------

def test_anchor_check_receives_commitment_and_root(package_a):
    seen = []

    def fake_chain(commitment: bytes, root: bytes) -> bool:
        seen.append((commitment, root))
        return True

    result = verify_disclosure(package_a, anchor_check=fake_chain)
    assert result.anchored is True and result.ok
    assert seen == [(COMMITMENT, bytes.fromhex(package_a["case_root"]))]


def test_unanchored_root_is_reported(package_a):
    result = verify_disclosure(package_a, anchor_check=lambda c, r: False)
    assert result.consistent and result.anchored is False and not result.ok
    assert any("not anchored" in reason for reason in result.reasons)


def test_unreachable_chain_never_counts_as_anchored(package_a):
    def broken(commitment, root):
        raise ConnectionError("node is down")

    result = verify_disclosure(package_a, anchor_check=broken)
    assert result.anchored is False and not result.ok


def test_without_an_anchor_check_the_result_says_so(package_a):
    result = verify_disclosure(package_a)
    assert result.consistent and result.anchored is None


def test_the_original_file_can_be_matched_to_the_ingest_hash(package_a):
    assert verify_disclosure(package_a, file_bytes=FILE_A).file_matches is True
    wrong = verify_disclosure(package_a, file_bytes=FILE_A + b"!")
    assert wrong.file_matches is False and not wrong.ok


# ---- Refusals and malformed input ----------

def test_building_for_an_unknown_item_is_refused(case):
    with pytest.raises(ValueError):
        build_disclosure(SALT, COMMITMENT, case.events, "item-Z")


def test_building_from_a_broken_chain_is_refused(case):
    case.events[2].output_hash = "00" * 32  # item-A's COPY event altered after the fact
    with pytest.raises(ValueError):
        build_disclosure(SALT, COMMITMENT, case.events, "item-A")


def test_commitment_must_be_32_bytes(case):
    with pytest.raises(ValueError):
        build_disclosure(SALT, b"short", case.events, "item-A")


@pytest.mark.parametrize("bad", [
    None, "text", [], {}, {"version": 99},
    {"version": 1, "case_salt": "zz", "case_commitment": "", "case_root": "",
     "evidence_id": "x", "events": []},
])
def test_malformed_packages_fail_without_raising(bad):
    result = verify_disclosure(bad)
    assert not result.consistent and not result.ok


def test_missing_keys_fail_without_raising(package_a):
    bad = copy.deepcopy(package_a)
    del bad["events"][0]["proof"]
    assert not verify_disclosure(bad).consistent

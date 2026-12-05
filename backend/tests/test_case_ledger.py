"""Persistent custody ledger, roots, anchors and disclosure (ADR-001 sections 5, 6, 9)."""
import threading
import uuid
from hashlib import sha256

import pytest
from sqlalchemy import select, text

from app.database.orm import AppendOnlyError, CaseRootRow, CustodyEventRow, EvidenceRow
from app.services.case_ledger import CaseLedger, LedgerError
from app.services.case_service import CaseNotFoundError, CaseService
from app.services.disclosure import verify_disclosure
from app.services.merkle import entry_hashes_from_events, merkle_root


def h(label: str) -> bytes:
    return sha256(label.encode()).digest()


def add_item(session, case_id: str) -> str:
    evidence_id = str(uuid.uuid4())
    session.add(EvidenceRow(
        evidence_id=evidence_id, case_id=case_id, extension="png", size_bytes=10,
        sha256_original="00" * 32, sha256_copy="00" * 32, cid_original="bafk-original",
        cid_copy="bafk-copy",
    ))
    session.flush()
    return evidence_id


@pytest.fixture()
def world(session, kek):
    case = CaseService(session, kek).create_case()
    ledger = CaseLedger(session, clock=lambda: 1_700_000_000_000)
    return case, ledger, session


def ingest_item(world, label="a"):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    ledger.append_event(case.case_id, item, "INGEST", h(f"{label}-original"))
    ledger.append_event(case.case_id, item, "COPY", h(f"{label}-copy"))
    ledger.append_event(case.case_id, item, "STORE", h(f"{label}-store"))
    return item


# ---- Appending events ----------------------------------------------------------------------

def test_events_get_a_sequence_and_link_to_the_previous_entry(world):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    first = ledger.append_event(case.case_id, item, "INGEST", h("o"))
    second = ledger.append_event(case.case_id, item, "COPY", h("c"))
    assert (first.case_seq, second.case_seq) == (1, 2)
    assert first.prev_entry_hash == "00" * 32
    assert second.prev_entry_hash == first.entry_hash


def test_each_item_has_its_own_chain_but_the_sequence_is_shared(world):
    case, ledger, session = world
    a, b = add_item(session, case.case_id), add_item(session, case.case_id)
    ea1 = ledger.append_event(case.case_id, a, "INGEST", h("a1"))
    eb1 = ledger.append_event(case.case_id, b, "INGEST", h("b1"))
    ea2 = ledger.append_event(case.case_id, a, "COPY", h("a2"))
    assert [ea1.case_seq, eb1.case_seq, ea2.case_seq] == [1, 2, 3]
    assert eb1.prev_entry_hash == "00" * 32  # item b starts its own chain
    assert ea2.prev_entry_hash == ea1.entry_hash


def test_the_first_event_of_an_item_must_be_ingest(world):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    with pytest.raises(LedgerError, match="INGEST"):
        ledger.append_event(case.case_id, item, "COPY", h("c"))


def test_an_item_cannot_be_ingested_twice(world):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    ledger.append_event(case.case_id, item, "INGEST", h("o"))
    with pytest.raises(LedgerError, match="already"):
        ledger.append_event(case.case_id, item, "INGEST", h("o2"))


def test_invalid_stage_and_hash_are_rejected(world):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    with pytest.raises(ValueError):
        ledger.append_event(case.case_id, item, "BOGUS", h("x"))
    with pytest.raises(ValueError):
        ledger.append_event(case.case_id, item, "INGEST", b"short")


def test_unknown_or_foreign_evidence_is_rejected(world, session, kek):
    case, ledger, _ = world
    with pytest.raises(LedgerError, match="not found"):
        ledger.append_event(case.case_id, str(uuid.uuid4()), "INGEST", h("x"))
    other = CaseService(session, kek).create_case()
    foreign = add_item(session, other.case_id)
    with pytest.raises(LedgerError, match="not found"):
        ledger.append_event(case.case_id, foreign, "INGEST", h("x"))


def test_unknown_case_is_rejected(world):
    _, ledger, _ = world
    with pytest.raises(CaseNotFoundError):
        ledger.append_event(str(uuid.uuid4()), str(uuid.uuid4()), "INGEST", h("x"))


def test_case_level_stages_use_the_case_id_as_subject(world):
    case, ledger, session = world
    item = ingest_item(world)
    summary = ledger.append_event(case.case_id, case.case_id, "SUMMARY", h("summary"))
    report = ledger.append_event(case.case_id, case.case_id, "REPORT", h("report"))
    assert summary.prev_entry_hash == "00" * 32  # its own chain, separate from the items
    assert report.prev_entry_hash == summary.entry_hash
    with pytest.raises(LedgerError, match="case-level"):
        ledger.append_event(case.case_id, item, "SUMMARY", h("x"))
    with pytest.raises(LedgerError, match="evidence item"):
        ledger.append_event(case.case_id, case.case_id, "FORENSICS", h("x"))


def test_events_persist_and_reload_unchanged(world):
    case, ledger, session = world
    item = add_item(session, case.case_id)
    created = ledger.append_event(case.case_id, item, "INGEST", h("o"))
    session.expire_all()
    assert ledger.events_for_case(case.case_id) == [created]
    assert ledger.events_for_subject(case.case_id, item) == [created]


# ---- Verification and tamper detection -----------------------------------------------------

def test_a_fresh_case_verifies(world):
    case, ledger, _ = world
    ingest_item(world, "a")
    ingest_item(world, "b")
    ledger.record_root(case.case_id)
    check = ledger.verify_case(case.case_id)
    assert check.ok and check.problems == []


def test_altering_a_stored_event_is_detected(world):
    case, ledger, session = world
    ingest_item(world)
    session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 2"),
                    {"h": "ab" * 32})  # direct SQL bypasses the ORM guard
    check = ledger.verify_case(case.case_id)
    assert not check.ok and any("broken" in p for p in check.problems)


def test_removing_a_stored_event_is_detected(world):
    case, ledger, session = world
    ingest_item(world)
    session.execute(text("DELETE FROM custody_events WHERE case_seq = 2"))
    check = ledger.verify_case(case.case_id)
    assert not check.ok and any("gaps" in p for p in check.problems)


def test_the_orm_refuses_to_change_or_delete_events(world):
    case, ledger, session = world
    ingest_item(world)
    session.commit()
    row = session.execute(select(CustodyEventRow)).scalars().first()
    row.output_hash = "cd" * 32
    with pytest.raises(AppendOnlyError):
        session.flush()
    session.rollback()
    row = session.execute(select(CustodyEventRow)).scalars().first()
    session.delete(row)
    with pytest.raises(AppendOnlyError):
        session.flush()
    session.rollback()


# ---- Roots and anchors ---------------------------------------------------------------------

def test_record_root_matches_the_merkle_tree_of_the_events(world):
    case, ledger, session = world
    ingest_item(world)
    entry = ledger.record_root(case.case_id)
    events = ledger.events_for_case(case.case_id)
    assert entry.root == merkle_root(case.case_salt, entry_hashes_from_events(events))
    assert entry.event_count == 3 and entry.index == 0


def test_record_root_is_idempotent_until_new_events_arrive(world):
    case, ledger, _ = world
    item = ingest_item(world)
    first = ledger.record_root(case.case_id)
    assert ledger.record_root(case.case_id) == first
    assert len(ledger.root_history(case.case_id)) == 1
    ledger.append_event(case.case_id, item, "OCR", h("ocr"))
    second = ledger.record_root(case.case_id)
    assert second.index == 1 and second.event_count == 4 and second.root != first.root


def test_roots_survive_a_reload(world):
    case, ledger, session = world
    ingest_item(world)
    entry = ledger.record_root(case.case_id)
    session.commit()
    session.expire_all()
    assert ledger.root_history(case.case_id).entries == (entry,)


def test_a_case_without_events_has_no_root(world):
    case, ledger, _ = world
    with pytest.raises(LedgerError, match="no custody events"):
        ledger.record_root(case.case_id)


def test_a_new_root_is_refused_if_the_ledger_no_longer_verifies(world):
    case, ledger, session = world
    item = ingest_item(world)
    ledger.record_root(case.case_id)
    session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 1"),
                    {"h": "ab" * 32})
    ledger.append_event(case.case_id, item, "OCR", h("ocr"))
    with pytest.raises(LedgerError, match="tampering"):
        ledger.record_root(case.case_id)
    assert not ledger.verify_case(case.case_id).ok


def test_the_anchor_can_be_recorded_once(world):
    case, ledger, _ = world
    ingest_item(world)
    ledger.record_root(case.case_id)
    entry = ledger.record_anchor(case.case_id, 0, "0xabc", 42)
    assert entry.tx_hash == "0xabc" and entry.block_number == 42
    with pytest.raises(LedgerError):
        ledger.record_anchor(case.case_id, 0, "0xdef", 43)
    with pytest.raises(LedgerError):
        ledger.record_anchor(case.case_id, 5, "0xabc", 1)


def test_the_orm_refuses_to_change_a_recorded_root(world):
    case, ledger, session = world
    ingest_item(world)
    ledger.record_root(case.case_id)
    ledger.record_anchor(case.case_id, 0, "0xabc", 42)
    session.commit()
    row = session.execute(select(CaseRootRow)).scalars().first()
    row.root = "ff" * 32
    with pytest.raises(AppendOnlyError):
        session.flush()
    session.rollback()
    row = session.execute(select(CaseRootRow)).scalars().first()
    row.tx_hash = "0xother"
    with pytest.raises(AppendOnlyError):
        session.flush()
    session.rollback()
    row = session.execute(select(CaseRootRow)).scalars().first()
    session.delete(row)
    with pytest.raises(AppendOnlyError):
        session.flush()
    session.rollback()


# ---- Disclosure ----------------------------------------------------------------------------

def test_disclosure_needs_a_recorded_root(world):
    case, ledger, _ = world
    item = ingest_item(world)
    with pytest.raises(LedgerError, match="no root"):
        ledger.disclosure(case.case_id, item)


def test_disclosure_verifies_against_the_recorded_root(world):
    case, ledger, _ = world
    item = ingest_item(world, "a")
    ingest_item(world, "b")
    entry = ledger.record_root(case.case_id)
    package = ledger.disclosure(case.case_id, item)
    result = verify_disclosure(
        package, anchor_check=lambda c, r: c == case.case_commitment and r == entry.root
    )
    assert result.ok, result.reasons
    assert [e["stage"] for e in package["events"]] == ["INGEST", "COPY", "STORE"]


def test_disclosure_uses_the_recorded_root_not_later_events(world):
    case, ledger, _ = world
    item = ingest_item(world)
    recorded = ledger.record_root(case.case_id)
    ledger.append_event(case.case_id, item, "OCR", h("later"))  # not covered by a recorded root
    package = ledger.disclosure(case.case_id, item)
    assert package["case_root"] == recorded.root.hex()
    assert len(package["events"]) == 3 and verify_disclosure(package).consistent


def test_disclosure_includes_the_anchor_once_recorded(world):
    case, ledger, _ = world
    item = ingest_item(world)
    ledger.record_root(case.case_id)
    assert ledger.disclosure(case.case_id, item)["anchor"] is None
    ledger.record_anchor(case.case_id, 0, "0xabc", 42)
    assert ledger.disclosure(case.case_id, item)["anchor"] == {
        "tx_hash": "0xabc", "block_number": 42, "index": 0}


def test_disclosure_of_a_chosen_older_root(world):
    case, ledger, _ = world
    item = ingest_item(world)
    old = ledger.record_root(case.case_id)
    ledger.append_event(case.case_id, item, "OCR", h("ocr"))
    ledger.record_root(case.case_id)
    package = ledger.disclosure(case.case_id, item, root_index=0)
    assert package["case_root"] == old.root.hex() and len(package["events"]) == 3
    with pytest.raises(LedgerError):
        ledger.disclosure(case.case_id, item, root_index=9)


def test_disclosure_refuses_when_stored_events_no_longer_match(world):
    case, ledger, session = world
    item = ingest_item(world)
    ledger.record_root(case.case_id)
    session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 2"),
                    {"h": "ab" * 32})
    with pytest.raises(LedgerError):
        ledger.disclosure(case.case_id, item)


def test_disclosure_reveals_nothing_about_other_items(world):
    case, ledger, session = world
    item = ingest_item(world, "a")
    other = ingest_item(world, "b")
    ledger.record_root(case.case_id)
    package_text = str(ledger.disclosure(case.case_id, item))
    assert other not in package_text
    for event in ledger.events_for_subject(case.case_id, other):
        assert event.entry_hash not in package_text


# ---- Concurrency (needs a real database server) --------------------------------------------

def test_concurrent_writers_keep_the_sequence_and_chains_intact(engine, factory, kek):
    if engine.dialect.name != "postgresql":
        pytest.skip("row locking needs PostgreSQL")
    with factory.begin() as setup:
        case = CaseService(setup, kek).create_case()
        items = [add_item(setup, case.case_id) for _ in range(4)]
    errors = []

    def work(item):
        try:
            with factory.begin() as session:
                CaseLedger(session).append_event(case.case_id, item, "INGEST", h(f"{item}-0"))
            for n in range(1, 8):
                with factory.begin() as session:
                    CaseLedger(session).append_event(case.case_id, item, "OCR", h(f"{item}-{n}"))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(item,)) for item in items]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    with factory() as session:
        ledger = CaseLedger(session)
        events = ledger.events_for_case(case.case_id)
        assert [e.case_seq for e in events] == list(range(1, 33))
        assert ledger.verify_case(case.case_id).ok

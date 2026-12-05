"""Append-only root history per case (ADR-001 sections 6 and 9)."""
import dataclasses
from hashlib import sha256

import pytest

from app.services.merkle import merkle_root
from app.services.root_history import RootHistory

SALT = bytes(range(32))


def H(data: bytes) -> bytes:
    return sha256(data).digest()


def entries(n: int) -> list[bytes]:
    return [H(f"entry-{i}".encode()) for i in range(n)]


def grown_history(counts=(2, 4, 5)) -> RootHistory:
    leaves = entries(max(counts))
    history = RootHistory(SALT)
    for i, count in enumerate(counts):
        history.append_from_entries(leaves[:count], created_ms=1000 + i)
    return history


def test_new_history_is_empty():
    history = RootHistory(SALT)
    assert len(history) == 0 and history.latest() is None


def test_entries_get_sequential_indices_and_latest_is_the_newest():
    history = grown_history()
    assert [e.index for e in history.entries] == [0, 1, 2]
    assert history.latest().index == 2 and history.latest().event_count == 5


def test_roots_match_the_merkle_tree_of_the_first_n_events():
    leaves = entries(5)
    history = grown_history()
    assert history.entries[0].root == merkle_root(SALT, leaves[:2])
    assert history.entries[2].root == merkle_root(SALT, leaves[:5])


def test_duplicate_root_is_rejected():
    history = grown_history()
    with pytest.raises(ValueError):
        history.append(history.entries[0].root, event_count=9, created_ms=5000)


def test_event_count_must_strictly_increase():
    history = grown_history()
    with pytest.raises(ValueError):
        history.append(H(b"new root"), event_count=5, created_ms=5000)  # not larger than 5
    with pytest.raises(ValueError):
        history.append(H(b"new root"), event_count=3, created_ms=5000)  # smaller


def test_time_cannot_go_backwards():
    history = grown_history()
    with pytest.raises(ValueError):
        history.append(H(b"new root"), event_count=6, created_ms=1)


@pytest.mark.parametrize("root", [b"short", bytes(32)])
def test_invalid_roots_are_rejected(root):
    with pytest.raises(ValueError):
        RootHistory(SALT).append(root, event_count=1, created_ms=1)


def test_event_count_must_be_positive():
    with pytest.raises(ValueError):
        RootHistory(SALT).append(H(b"r"), event_count=0, created_ms=1)


def test_entries_are_immutable():
    entry = grown_history().entries[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.root = H(b"forged")


def test_the_exposed_entry_list_cannot_be_used_to_edit_history():
    history = grown_history()
    assert isinstance(history.entries, tuple)
    with pytest.raises(AttributeError):
        history.entries.append(None)


def test_contains_and_index_of():
    history = grown_history()
    root = history.entries[1].root
    assert history.contains(root) and history.index_of(root) == 1
    assert not history.contains(H(b"unknown")) and history.index_of(H(b"unknown")) is None


# ---- Recording the anchor ----------

def test_anchor_info_can_be_recorded_once_and_root_stays_the_same():
    history = grown_history()
    root_before = history.entries[1].root
    updated = history.record_anchor(1, "0xabc123", 42)
    assert updated.tx_hash == "0xabc123" and updated.block_number == 42
    assert history.entries[1].root == root_before
    with pytest.raises(ValueError):
        history.record_anchor(1, "0xdef456", 43)  # cannot be changed afterwards


def test_record_anchor_rejects_unknown_index_and_bad_values():
    history = grown_history()
    with pytest.raises(IndexError):
        history.record_anchor(9, "0xabc", 1)
    with pytest.raises(ValueError):
        history.record_anchor(0, "", 1)


# ---- Consistency with the current leaf list ----------

def test_honest_growth_is_consistent():
    leaves = entries(5)
    assert grown_history().check_against_events(leaves)


def test_extra_later_events_keep_old_roots_consistent():
    leaves = entries(8)  # more events were added after the last recorded root
    assert grown_history().check_against_events(leaves)


def test_rewriting_an_old_event_is_detected():
    leaves = entries(5)
    leaves[1] = H(b"rewritten event")  # an event covered by every recorded root
    assert not grown_history().check_against_events(leaves)


def test_rewriting_a_later_event_breaks_only_roots_that_cover_it():
    leaves = entries(5)
    leaves[4] = H(b"rewritten latest event")  # covered only by the newest root
    history = grown_history()
    assert not history.check_against_events(leaves)
    assert history.entries[0].root == merkle_root(SALT, leaves[:2])  # old roots still match


def test_removed_events_are_detected():
    assert not grown_history().check_against_events(entries(3))  # history claims 5 events


def test_reordered_events_are_detected():
    leaves = entries(5)
    leaves[0], leaves[1] = leaves[1], leaves[0]
    assert not grown_history().check_against_events(leaves)


def test_a_history_for_one_case_does_not_match_another_cases_salt():
    other = RootHistory(bytes(range(1, 33)))
    for entry in grown_history().entries:
        other.append(entry.root, entry.event_count, entry.created_ms)
    assert not other.check_against_events(entries(5))


# ---- Saving and loading ----------

def test_history_survives_save_and_load():
    history = grown_history()
    history.record_anchor(0, "0xabc", 10)
    restored = RootHistory.from_dicts(SALT, history.to_dicts())
    assert restored.entries == history.entries
    assert restored.check_against_events(entries(5))


def test_loading_rejects_gaps_in_the_indices():
    rows = grown_history().to_dicts()
    rows[1]["index"] = 5
    with pytest.raises(ValueError):
        RootHistory.from_dicts(SALT, rows)


def test_salt_must_be_32_bytes():
    with pytest.raises(ValueError):
        RootHistory(b"short")

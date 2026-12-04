"""Append-only history of a case's Merkle roots (ADR-001 sections 6 and 9).

The case's leaf list only grows, so every new root covers all earlier leaves. The history records
each root together with how many events it covers. Rules (they mirror the EvidenceRegistry
contract):

* entries are only ever appended; an existing entry never changes;
* a root that is already in the history cannot be appended again (no duplicates);
* the number of covered events must strictly increase (the leaf list only grows);
* time never goes backwards;
* the anchoring transaction can be recorded ONCE per entry, after the root has been anchored.

``check_against_events`` is the key integrity test: every historical root must equal the root of the
first ``event_count`` events of the CURRENT leaf list. If anyone rewrites an old event, the old
roots no longer match and the history is reported as inconsistent.

This is the in-memory model; saving it in PostgreSQL is a separate task.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional, Sequence

from app.services.merkle import merkle_root

ZERO_ROOT = bytes(32)


@dataclass(frozen=True)
class RootEntry:
    """One historical root of a case. Frozen: it cannot be edited after it is created."""

    index: int
    root: bytes
    event_count: int
    created_ms: int
    tx_hash: Optional[str] = None
    block_number: Optional[int] = None


class RootHistory:
    """Append-only list of ``RootEntry`` for one case."""

    def __init__(self, case_salt: bytes) -> None:
        if len(case_salt) != 32:
            raise ValueError("case_salt must be 32 bytes")
        self._salt = bytes(case_salt)
        self._entries: list[RootEntry] = []

    # ---- reading ------------------------------------------------------------------------------
    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> tuple[RootEntry, ...]:
        return tuple(self._entries)

    def latest(self) -> Optional[RootEntry]:
        return self._entries[-1] if self._entries else None

    def contains(self, root: bytes) -> bool:
        return any(entry.root == root for entry in self._entries)

    def index_of(self, root: bytes) -> Optional[int]:
        for entry in self._entries:
            if entry.root == root:
                return entry.index
        return None

    # ---- appending ----------------------------------------------------------------------------
    def append(self, root: bytes, event_count: int, created_ms: int) -> RootEntry:
        """Append a new root. Raises ``ValueError`` if any append-only rule would be broken."""
        if len(root) != 32 or root == ZERO_ROOT:
            raise ValueError("root must be 32 non-zero bytes")
        if event_count < 1:
            raise ValueError("event_count must be at least 1")
        if self.contains(root):
            raise ValueError("this root is already in the history")
        previous = self.latest()
        if previous is not None:
            if event_count <= previous.event_count:
                raise ValueError("event_count must strictly increase (the leaf list only grows)")
            if created_ms < previous.created_ms:
                raise ValueError("created_ms must not go backwards")
        entry = RootEntry(
            index=len(self._entries), root=bytes(root), event_count=event_count,
            created_ms=created_ms,
        )
        self._entries.append(entry)
        return entry

    def append_from_entries(self, entry_hashes: Sequence[bytes], created_ms: int) -> RootEntry:
        """Compute the root over ``entry_hashes`` (in case_seq order) and append it."""
        root = merkle_root(self._salt, entry_hashes)
        return self.append(root, len(entry_hashes), created_ms)

    def record_anchor(self, index: int, tx_hash: str, block_number: int) -> RootEntry:
        """Attach the anchoring transaction to an entry. Allowed once; the root never changes."""
        if not 0 <= index < len(self._entries):
            raise IndexError("no such history entry")
        current = self._entries[index]
        if current.tx_hash is not None:
            raise ValueError("this entry already has an anchoring transaction")
        if not tx_hash or block_number < 0:
            raise ValueError("tx_hash and a non-negative block_number are required")
        updated = replace(current, tx_hash=tx_hash, block_number=block_number)
        self._entries[index] = updated
        return updated

    # ---- integrity ----------------------------------------------------------------------------
    def check_against_events(self, entry_hashes: Sequence[bytes]) -> bool:
        """True if every historical root equals the root of the first ``event_count`` events.

        ``entry_hashes`` is the current full leaf list in case_seq order. Fails if an old event was
        rewritten, removed or reordered, or if the history claims more events than exist.
        """
        for entry in self._entries:
            if entry.event_count > len(entry_hashes):
                return False
            if merkle_root(self._salt, entry_hashes[: entry.event_count]) != entry.root:
                return False
        return True

    # ---- saving and loading -------------------------------------------------------------------
    def to_dicts(self) -> list[dict]:
        return [
            {
                "index": e.index, "root": e.root.hex(), "event_count": e.event_count,
                "created_ms": e.created_ms, "tx_hash": e.tx_hash, "block_number": e.block_number,
            }
            for e in self._entries
        ]

    @classmethod
    def from_dicts(cls, case_salt: bytes, rows: Sequence[dict]) -> "RootHistory":
        history = cls(case_salt)
        for position, row in enumerate(sorted(rows, key=lambda r: r["index"])):
            if row["index"] != position:
                raise ValueError("history indices must be 0, 1, 2, ... without gaps")
            entry = history.append(
                bytes.fromhex(row["root"]), row["event_count"], row["created_ms"]
            )
            if row.get("tx_hash"):
                history.record_anchor(entry.index, row["tx_hash"], row["block_number"])
        return history

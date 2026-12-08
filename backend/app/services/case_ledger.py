"""Persistent custody ledger, Merkle roots and disclosure for cases (ADR-001 sections 5, 6, 9).

``append_event`` is the single way to add a custody event. It locks the case row, assigns the next
``case_seq`` and links the event to the previous entry of the same chain:

* an evidence item has its own chain (key = evidence_id) that must start with INGEST;
* case-level stages (SUMMARY, REPORT) form a separate chain keyed by the case_id.

``record_root`` appends the case's current Merkle root to the append-only root history (and refuses
to do so over a ledger that does not verify), ``record_anchor`` attaches the on-chain transaction
once, ``disclosure`` builds a selective-disclosure package for one evidence item against a
RECORDED root, and ``verify_case`` re-checks everything.

The caller owns the database transaction.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.orm import CaseRootRow, CaseRow, CustodyEventRow, EvidenceRow
from app.models.ledger import _ALLOWED_STAGES, CustodyEvent, compute_entry_hash, verify_chain
from app.services.case_service import CaseNotFoundError, normalise_id
from app.services.disclosure import build_disclosure
from app.services.merkle import entry_hashes_from_events, merkle_root
from app.services.root_history import RootEntry, RootHistory

CASE_LEVEL_STAGES = frozenset({"SUMMARY", "REPORT"})
ZERO_HASH = bytes(32)


class LedgerError(Exception):
    """A ledger rule was broken, or stored data does not match."""


@dataclass
class LedgerCheck:
    ok: bool
    problems: list[str] = field(default_factory=list)


def _to_event(row: CustodyEventRow) -> CustodyEvent:
    return CustodyEvent(
        evidence_id=row.subject_id, stage=row.stage, output_hash=row.output_hash,
        timestamp_ms=row.timestamp_ms, prev_entry_hash=row.prev_entry_hash,
        entry_hash=row.entry_hash, case_seq=row.case_seq,
    )


class CaseLedger:
    def __init__(self, session: Session, clock: Optional[Callable[[], int]] = None) -> None:
        self._s = session
        self._clock = clock or (lambda: int(time.time() * 1000))

    # ---- internals ----------------------------------------------------------------------
    def _case(self, case_id: str, lock: bool = False) -> CaseRow:
        query = select(CaseRow).where(CaseRow.case_id == normalise_id(case_id, "case_id"))
        if lock:
            query = query.with_for_update()  # serialise writers to one case (PostgreSQL)
        row = self._s.execute(query).scalar_one_or_none()
        if row is None:
            raise CaseNotFoundError("case not found")
        return row

    def _rows(self, case_id: str) -> list[CustodyEventRow]:
        return list(self._s.execute(
            select(CustodyEventRow).where(CustodyEventRow.case_id == case_id)
            .order_by(CustodyEventRow.case_seq)
        ).scalars())

    def _root_rows(self, case_id: str) -> list[CaseRootRow]:
        return list(self._s.execute(
            select(CaseRootRow).where(CaseRootRow.case_id == case_id).order_by(CaseRootRow.idx)
        ).scalars())

    def _history(self, case: CaseRow) -> RootHistory:
        rows = [
            {"index": r.idx, "root": r.root, "event_count": r.event_count,
             "created_ms": r.created_ms, "tx_hash": r.tx_hash, "block_number": r.block_number}
            for r in self._root_rows(case.case_id)
        ]
        try:
            return RootHistory.from_dicts(bytes(case.case_salt), rows)
        except (ValueError, IndexError) as exc:
            raise LedgerError(f"the stored root history is invalid: {exc}") from exc

    def _chain_problems(self, case: CaseRow, events: list[CustodyEvent]) -> list[str]:
        """Sequence and chain checks shared by ``verify_case`` and ``record_root``."""
        problems: list[str] = []
        if [e.case_seq for e in events] != list(range(1, len(events) + 1)):
            problems.append("case_seq has gaps or duplicates (an event may have been removed)")
        chains: dict[str, list[CustodyEvent]] = {}
        for event in events:
            chains.setdefault(event.evidence_id, []).append(event)
        for subject_id, chain in chains.items():
            if not verify_chain(chain):
                problems.append(f"the custody chain of {subject_id} is broken or altered")
            if subject_id != case.case_id and chain[0].stage != "INGEST":
                problems.append(f"the custody chain of {subject_id} does not start with INGEST")
        return problems

    # ---- custody events -----------------------------------------------------------------
    def append_event(
        self, case_id: str, subject_id: str, stage: str, output_hash: bytes,
        timestamp_ms: Optional[int] = None,
    ) -> CustodyEvent:
        """Append one custody event. ``subject_id`` is an evidence_id or, for SUMMARY/REPORT, the
        case_id. ``output_hash`` is the 32-byte hash of the stage output."""
        case = self._case(case_id, lock=True)
        subject_id = normalise_id(subject_id, "subject_id")
        if stage not in _ALLOWED_STAGES:
            raise ValueError(f"unknown custody stage: {stage}")
        if not isinstance(output_hash, (bytes, bytearray)) or len(output_hash) != 32:
            raise ValueError("output_hash must be 32 bytes")

        case_level = subject_id == case.case_id
        if case_level and stage not in CASE_LEVEL_STAGES:
            raise LedgerError(f"stage {stage} belongs to an evidence item, not to the case")
        if not case_level:
            if stage in CASE_LEVEL_STAGES:
                raise LedgerError(f"stage {stage} is case-level: use the case_id as subject")
            item = self._s.get(EvidenceRow, subject_id)
            if item is None or item.case_id != case.case_id:
                raise LedgerError("evidence item not found in this case")

        last = self._s.execute(
            select(CustodyEventRow)
            .where(
                CustodyEventRow.case_id == case.case_id,
                CustodyEventRow.subject_id == subject_id,
            )
            .order_by(CustodyEventRow.case_seq.desc()).limit(1)
        ).scalar_one_or_none()
        if not case_level:
            if last is None and stage != "INGEST":
                raise LedgerError("the first custody event of an evidence item must be INGEST")
            if last is not None and stage == "INGEST":
                raise LedgerError("this evidence item has already been ingested")

        next_seq = (self._s.execute(
            select(func.max(CustodyEventRow.case_seq))
            .where(CustodyEventRow.case_id == case.case_id)
        ).scalar() or 0) + 1
        prev = bytes.fromhex(last.entry_hash) if last is not None else ZERO_HASH
        stamp = self._clock() if timestamp_ms is None else timestamp_ms
        entry = compute_entry_hash(prev, stage, bytes(output_hash), stamp)
        row = CustodyEventRow(
            case_id=case.case_id, subject_id=subject_id, case_seq=next_seq, stage=stage,
            output_hash=bytes(output_hash).hex(), timestamp_ms=stamp,
            prev_entry_hash=prev.hex(), entry_hash=entry.hex(),
        )
        self._s.add(row)
        self._s.flush()
        return _to_event(row)

    def events_for_case(self, case_id: str) -> list[CustodyEvent]:
        return [_to_event(r) for r in self._rows(self._case(case_id).case_id)]

    def events_for_subject(self, case_id: str, subject_id: str) -> list[CustodyEvent]:
        subject_id = normalise_id(subject_id, "subject_id")
        return [e for e in self.events_for_case(case_id) if e.evidence_id == subject_id]

    # ---- roots and anchors --------------------------------------------------------------
    def commitment_for(self, case_id: str) -> bytes:
        """The case commitment H(case_id || salt): the only case identifier put on the chain."""
        return bytes(self._case(case_id).case_commitment)

    def root_history(self, case_id: str) -> RootHistory:
        return self._history(self._case(case_id))

    def record_root(self, case_id: str) -> RootEntry:
        """Record the case's current Merkle root. Idempotent when nothing new has happened."""
        case = self._case(case_id, lock=True)
        events = [_to_event(r) for r in self._rows(case.case_id)]
        if not events:
            raise LedgerError("the case has no custody events yet")
        problems = self._chain_problems(case, events)
        if problems:
            raise LedgerError(
                "the custody ledger does not verify (possible tampering): "
                + "; ".join(problems) + "; refusing to record a new root"
            )
        entries = entry_hashes_from_events(events)
        history = self._history(case)
        if not history.check_against_events(entries):
            raise LedgerError(
                "the recorded roots do not match the custody events (possible tampering); "
                "refusing to record a new root"
            )
        latest = history.latest()
        if latest is not None and latest.event_count == len(events):
            return latest
        created_ms = max(self._clock(), latest.created_ms if latest else 0)
        entry = history.append_from_entries(entries, created_ms)
        self._s.add(CaseRootRow(
            case_id=case.case_id, idx=entry.index, root=entry.root.hex(),
            event_count=entry.event_count, created_ms=entry.created_ms,
        ))
        self._s.flush()
        return entry

    def record_anchor(self, case_id: str, index: int, tx_hash: str, block_number: int) -> RootEntry:
        """Attach the anchoring transaction to a recorded root (once)."""
        case = self._case(case_id, lock=True)
        history = self._history(case)
        try:
            entry = history.record_anchor(index, tx_hash, block_number)
        except (IndexError, ValueError) as exc:
            raise LedgerError(str(exc)) from exc
        row = next(r for r in self._root_rows(case.case_id) if r.idx == index)
        row.tx_hash, row.block_number = entry.tx_hash, entry.block_number
        self._s.flush()
        return entry

    # ---- disclosure and verification ----------------------------------------------------
    def disclosure(self, case_id: str, evidence_id: str, root_index: Optional[int] = None) -> dict:
        """Disclosure package for one evidence item, built against a RECORDED root so that the
        package root is the one that was (or will be) anchored. Defaults to the latest root."""
        case = self._case(case_id)
        rows = self._root_rows(case.case_id)
        if not rows:
            raise LedgerError("no root has been recorded for this case yet")
        try:
            root_row = rows[-1] if root_index is None else rows[root_index]
        except IndexError as exc:
            raise LedgerError("no such root") from exc
        events = [_to_event(r) for r in self._rows(case.case_id)][: root_row.event_count]
        recomputed = merkle_root(bytes(case.case_salt), entry_hashes_from_events(events))
        if recomputed.hex() != root_row.root:
            raise LedgerError("the recorded root does not match the custody events")
        anchor = None
        if root_row.tx_hash:
            anchor = {"tx_hash": root_row.tx_hash, "block_number": root_row.block_number,
                      "index": root_row.idx}
        try:
            return build_disclosure(
                bytes(case.case_salt), bytes(case.case_commitment), events,
                normalise_id(evidence_id, "evidence_id"), anchor=anchor,
            )
        except ValueError as exc:
            raise LedgerError(str(exc)) from exc

    def verify_case(self, case_id: str) -> LedgerCheck:
        """Re-check the whole case: sequence, every chain, and the root history."""
        case = self._case(case_id)
        events = [_to_event(r) for r in self._rows(case.case_id)]
        problems = self._chain_problems(case, events)
        try:
            history = self._history(case)
            if not history.check_against_events(entry_hashes_from_events(events)):
                problems.append("the recorded roots do not match the custody events")
        except LedgerError as exc:
            problems.append(str(exc))
        return LedgerCheck(ok=not problems, problems=problems)

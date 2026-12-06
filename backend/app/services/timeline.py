"""Case timeline (Section 9): the custody events of a case in the order they happened.

The timeline answers "what was done to this evidence, and when". It is built only from the custody
log, so it holds stages, times and hashes, never evidence content or personal data. It shows when
evidence was PRESERVED and processed. It does not read dates out of the messages themselves
(that would need the dates inside the OCR text, which is outside FYP-1).
"""
from __future__ import annotations

from datetime import datetime, timezone

SCHEMA_VERSION = "1.0"

STAGE_TEXT = {
    "INGEST": "Evidence received and the original file hashed (SHA-256)",
    "COPY": "Working copy made and hashed",
    "STORE": "Original and working copy stored, encrypted",
    "OCR": "Text extracted from the file",
    "FORENSICS": "Image forensics run (perceptual hash, error-level analysis)",
    "CLASSIFY": "Text classified by the model",
    "SUMMARY": "Case summary generated",
    "REPORT": "Report generated",
}


def iso_utc(timestamp_ms: int) -> str:
    return datetime.fromtimestamp(timestamp_ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_timeline(events, case_id: str) -> list:
    """Return the entries ordered by time, then by their position in the case log.

    ``events`` are ``CustodyEvent`` objects. Evidence items are numbered "Item 1, 2, ..." in the
    order they first appear, so a reader can follow one item without reading identifiers.
    """
    ordered = sorted(events, key=lambda e: (e.timestamp_ms, e.case_seq))
    numbers: dict = {}
    entries = []
    for n, event in enumerate(ordered, start=1):
        case_level = event.evidence_id == case_id
        item = None
        if not case_level:
            item = numbers.setdefault(event.evidence_id, len(numbers) + 1)
        entries.append({
            "position": n,
            "timestamp": iso_utc(event.timestamp_ms),
            "case_level": case_level,
            "item_number": item,
            "evidence_id": None if case_level else event.evidence_id,
            "stage": event.stage,
            "description": STAGE_TEXT.get(event.stage, event.stage),
            "output_hash": event.output_hash,
            "entry_hash": event.entry_hash,
        })
    return entries


def timeline_payload(case_id: str, events) -> dict:
    return {"schema_version": SCHEMA_VERSION, "case_id": case_id,
            "entries": build_timeline(events, case_id)}

"""Report contents (Section 9, FR11): gathers what is stored for a case into one dictionary.

Sources (all already stored, nothing is recomputed from the evidence itself):
evidence rows (hashes), classification and forensics results, the severity assessment, the SLM
summary if one exists, the custody log (timeline), and the root history with its anchors.

The OCR text is NOT included unless ``include_text`` is true, and then only a short excerpt, so a
report that is shared does not carry the abusive messages by default.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy import select

from app.database.orm import EvidenceRow
from app.services.severity import SeverityService
from app.services.timeline import build_timeline, iso_utc

SCHEMA_VERSION = "1.0"
EXCERPT_CHARS = 300

DISCLAIMER = (
    "This report was produced by automated tools to help a human reviewer. Classification, "
    "forensic and severity results are indicators, not findings or proof. Check them against the "
    "original evidence before relying on them."
)
NOT_INCLUDED = (
    "Legal mapping (PECA sections) and reporting guidance are not part of this version. "
    "Nothing in this report has been submitted to any authority."
)


def _ms(moment: datetime) -> int:
    """Milliseconds since 1970 (UTC). SQLite returns naive datetimes; they are stored as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp() * 1000)


def _load(pipeline, case_id: str, subject: str, kind: str) -> Optional[dict]:
    try:
        return pipeline.load_result(case_id, subject, kind)
    except LookupError:
        return None


def _classification(result: Optional[dict]) -> Optional[dict]:
    if result is None:
        return None
    doxxing = result.get("doxxing") or {}
    model = result.get("model") or {}
    return {
        "status": result.get("status"),
        "label": result.get("label"),
        "confidence": result.get("confidence"),
        "low_confidence": bool(result.get("low_confidence")),
        "doxxing_detected": bool(doxxing.get("detected")),
        "doxxing_types": list(doxxing.get("match_types") or []),
        "language": result.get("language"),
        "model": model.get("name"),
    }


def _forensics(result: Optional[dict]) -> Optional[dict]:
    if result is None:
        return None
    ela = result.get("ela") or {}
    phash = result.get("phash") or {}
    return {
        "phash": phash.get("value"),
        "similar_evidence": [
            {"evidence_id": s.get("evidence_id"), "verdict": s.get("verdict")}
            for s in (result.get("similar_evidence") or [])
        ],
        "ela_available": bool(ela),
        "ela_mean_error": ela.get("mean_error"),
        "ela_p99_error": ela.get("p99_error"),
        "notes": list(result.get("notes") or []),
    }


def _summary(pipeline, case_id: str) -> Optional[dict]:
    result = _load(pipeline, case_id, case_id, "summary")
    if not result or result.get("status") != "ready" or not result.get("summary"):
        return None
    return {
        "text": result["summary"],
        "missing_info": list(result.get("missing_info") or []),
        "model": (result.get("model") or {}).get("name"),
        "generated_at": result.get("generated_at"),
        "disclaimer": result.get("disclaimer"),
    }


def build_report_data(
    pipeline, session, case_id: str, include_text: bool = False,
    clock: Optional[Callable[[], int]] = None,
) -> dict:
    """Assemble the report dictionary. Also refreshes the severity assessment, so the report
    never shows a stale level."""
    info = pipeline.cases.get_case(case_id)
    case_id = info.case_id
    now_ms = (clock or (lambda: int(time.time() * 1000)))()

    rows = session.execute(
        select(EvidenceRow).where(EvidenceRow.case_id == case_id)
        .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)
    ).scalars().all()

    items = []
    for number, row in enumerate(rows, start=1):
        item = {
            "item_number": number,
            "evidence_id": row.evidence_id,
            "added_at": iso_utc(_ms(row.created_at)),
            "file_type": row.extension,
            "size_bytes": row.size_bytes,
            "sha256_original": row.sha256_original,
            "sha256_working_copy": row.sha256_copy,
            "ocr_status": row.ocr_status,
            "classification": _classification(
                _load(pipeline, case_id, row.evidence_id, "classification")),
            "forensics": _forensics(_load(pipeline, case_id, row.evidence_id, "forensics")),
            "text_excerpt": None,
        }
        if include_text and row.cid_extracted_text:
            try:
                text = pipeline.load_object(case_id, row.evidence_id, "ocr_text").decode("utf-8")
                item["text_excerpt"] = text[:EXCERPT_CHARS]
            except LookupError:
                pass
        items.append(item)

    severity = SeverityService(session, pipeline, clock=lambda: now_ms).assess(case_id)
    check = pipeline.verify(case_id)
    roots = []
    for entry in pipeline.ledger.root_history(case_id).entries:
        roots.append({
            "index": entry.index, "root": entry.root.hex(), "event_count": entry.event_count,
            "recorded_at": iso_utc(entry.created_ms), "tx_hash": entry.tx_hash,
            "block_number": entry.block_number, "anchored": entry.tx_hash is not None,
        })
    events = pipeline.ledger.events_for_case(case_id)

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "case_created_at": iso_utc(_ms(info.created_at)),
        "generated_at": iso_utc(now_ms),
        "evidence": items,
        "severity": severity,
        "summary": _summary(pipeline, case_id),
        "timeline": build_timeline(events, case_id),
        "integrity": {
            "ledger_verified": bool(check.ok),
            "problems": list(check.problems),
            "event_count": len(events),
            "roots": roots,
            "anchored": any(r["anchored"] for r in roots),
        },
        "text_included": bool(include_text),
        "not_included": NOT_INCLUDED,
        "disclaimer": DISCLAIMER,
    }

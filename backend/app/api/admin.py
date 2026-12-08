"""Operator console API (admin accounts only): integrity metadata, never evidence content.

    GET  /api/admin/health                     one tile per service (database, IPFS, chain, OCR,
                                               classifier, SLM)
    GET  /api/admin/cases                      every case: short id, pseudonymous owner, counts,
                                               severity level, latest root, anchor state
    GET  /api/admin/cases/{id}/pipeline        the custody chain, the CIDs of the encrypted
                                               objects and the root history with anchors
    POST /api/admin/cases/{id}/verify          recompute the hash chain and Merkle roots
    POST /api/admin/cases/{id}/verify-chain    compare the roots with the chain

Nothing here decrypts anything: no case key is unwrapped, so no evidence, OCR text,
classification, summary or report can reach an operator. Owners are shown as the first 8 hex
characters of SHA-256(user id), never as an email address.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.api.cases import anchor_info, iso, item_type, latest_root
from app.auth.deps import require_admin
from app.database.orm import (
    CaseRootRow,
    CaseRow,
    CaseSeverityRow,
    CustodyEventRow,
    EvidenceRow,
    ResultObjectRow,
)
from app.runtime import Runtime, runtime_dependency
from app.services.blockchain_gateway import (
    anchoring_configured,
    cached_gateway,
    check_case_anchors,
)
from app.services.case_ledger import CaseLedger
from app.services.case_service import normalise_id
from app.services.health import admin_health

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

OPERATOR_NOTE = "Operator view: integrity metadata only."


def owner_pseudonym(owner_id: Optional[str]) -> Optional[str]:
    if not owner_id:
        return None
    return hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:8]


def _case_or_404(session, case_id: str) -> CaseRow:
    try:
        case_id = normalise_id(case_id, "case_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    row = session.get(CaseRow, case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Case not found.")
    return row


@router.get("/health")
def health():
    return admin_health()


@router.get("/cases")
def all_cases(runtime: Runtime = Depends(runtime_dependency)):
    with runtime.session_factory() as session:
        rows = session.execute(select(CaseRow).order_by(CaseRow.created_at.desc())).scalars()
        cases = []
        for row in rows:
            items = session.execute(select(func.count()).select_from(EvidenceRow)
                                    .where(EvidenceRow.case_id == row.case_id)).scalar_one()
            events = session.execute(select(func.count()).select_from(CustodyEventRow)
                                     .where(CustodyEventRow.case_id == row.case_id)).scalar_one()
            last_event = session.execute(
                select(func.max(CustodyEventRow.timestamp_ms))
                .where(CustodyEventRow.case_id == row.case_id)).scalar_one()
            severity = session.get(CaseSeverityRow, row.case_id)
            root = latest_root(session, row.case_id)
            cases.append({
                "case_id": row.case_id,
                "owner": owner_pseudonym(row.owner_id),
                "created_at": iso(row.created_at),
                "item_count": items,
                "event_count": events,
                "last_event_ms": last_event,
                "severity_level": severity.level if severity else None,
                "severity_status": severity.status if severity else None,
                "latest_root": root.root if root else None,
                "anchor": anchor_info(root),
            })
    return {"note": OPERATOR_NOTE, "cases": cases}


@router.get("/cases/{case_id}/pipeline")
def case_pipeline(case_id: str, runtime: Runtime = Depends(runtime_dependency)):
    with runtime.session_factory() as session:
        case = _case_or_404(session, case_id)
        case_id = case.case_id
        items = session.execute(
            select(EvidenceRow).where(EvidenceRow.case_id == case_id)
            .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)).scalars().all()
        numbers = {row.evidence_id: n for n, row in enumerate(items, start=1)}

        def subject(subject_id: str) -> str:
            return "case" if subject_id == case_id else f"Item {numbers.get(subject_id, '?')}"

        events = session.execute(
            select(CustodyEventRow).where(CustodyEventRow.case_id == case_id)
            .order_by(CustodyEventRow.case_seq)).scalars().all()
        objects = session.execute(
            select(ResultObjectRow).where(ResultObjectRow.case_id == case_id)
            .order_by(ResultObjectRow.id)).scalars().all()
        roots = session.execute(
            select(CaseRootRow).where(CaseRootRow.case_id == case_id)
            .order_by(CaseRootRow.idx)).scalars().all()
        return {
            "note": OPERATOR_NOTE,
            "case_id": case_id,
            "owner": owner_pseudonym(case.owner_id),
            "created_at": iso(case.created_at),
            "commitment": bytes(case.case_commitment).hex(),
            "items": [{
                "item_number": numbers[row.evidence_id], "evidence_id": row.evidence_id,
                "type": item_type(row.extension), "extension": row.extension,
                "size_bytes": row.size_bytes, "created_at": iso(row.created_at),
                "sha256": row.sha256_original, "ocr_status": row.ocr_status,
                "cid_original": row.cid_original, "cid_copy": row.cid_copy,
                "cid_extracted_text": row.cid_extracted_text,
            } for row in items],
            "objects": [{
                "kind": obj.kind, "subject": subject(obj.subject_id), "cid": obj.cid,
                "size_bytes": obj.size_bytes, "created_at": iso(obj.created_at),
            } for obj in objects],
            "events": [{
                "case_seq": e.case_seq, "stage": e.stage, "subject": subject(e.subject_id),
                "timestamp_ms": e.timestamp_ms, "output_hash": e.output_hash,
                "prev_entry_hash": e.prev_entry_hash, "entry_hash": e.entry_hash,
            } for e in events],
            "roots": [{
                "index": r.idx, "root": r.root, "event_count": r.event_count,
                "created_ms": r.created_ms, "tx_hash": r.tx_hash,
                "block_number": r.block_number,
            } for r in roots],
            "anchor": anchor_info(roots[-1] if roots else None),
        }


@router.post("/cases/{case_id}/verify")
def verify_ledger(case_id: str, runtime: Runtime = Depends(runtime_dependency)):
    """Recompute every hash link and every recorded Merkle root from the custody events."""
    with runtime.session_factory() as session:
        case = _case_or_404(session, case_id)
        ledger = CaseLedger(session)
        check = ledger.verify_case(case.case_id)
        events = len(ledger.events_for_case(case.case_id))
        roots = session.execute(select(func.count()).select_from(CaseRootRow)
                                .where(CaseRootRow.case_id == case.case_id)).scalar_one()
    return {"case_id": case.case_id, "ok": bool(check.ok), "problems": check.problems,
            "events_checked": events, "roots_checked": roots}


@router.post("/cases/{case_id}/verify-chain")
def verify_chain(case_id: str, runtime: Runtime = Depends(runtime_dependency)):
    """Compare the case's recorded roots with the anchors on the chain (read-only)."""
    with runtime.session_factory() as session:
        case = _case_or_404(session, case_id)
        if not anchoring_configured():
            return {"case_id": case.case_id, "status": "disabled", "ok": None,
                    "problems": [], "pending": [], "checked": 0,
                    "detail": "Anchoring is disabled on this server."}
        try:
            gateway = cached_gateway()
            report = check_case_anchors(CaseLedger(session), gateway, case.case_id)
        except Exception as exc:
            logger.error("On-chain check failed: %s", type(exc).__name__)
            return {"case_id": case.case_id, "status": "unreachable", "ok": False,
                    "problems": ["The blockchain node could not be reached."],
                    "pending": [], "checked": 0}
    return {"case_id": case.case_id, "status": "checked", "ok": bool(report.ok),
            "problems": report.problems, "pending": report.pending, "checked": report.checked}

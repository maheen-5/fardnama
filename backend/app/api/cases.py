"""A victim's own cases (owner only; another user's case answers 404).

    GET    /api/cases                                    my cases, newest first
    GET    /api/cases/{case_id}                          overview: items, results, severity,
                                                         ledger and anchor state
    DELETE /api/cases/{case_id}                          crypto-shred the case (permanent)
    GET    /api/cases/{case_id}/evidence/{eid}/ela       the ELA panel (PNG), 404 if none

The overview decrypts the case's derived results (classification, forensics, severity) for their
owner. It never returns the evidence files or their extracted text; those stay in the report,
which the owner generates with consent.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import func, select

from app.auth.deps import CurrentUser, check_case_owner, current_user
from app.database.orm import (
    CaseRootRow,
    CaseRow,
    CaseSeverityRow,
    CustodyEventRow,
    EvidenceRow,
)
from app.runtime import Runtime, runtime_dependency
from app.services.blockchain_gateway import anchoring_configured
from app.services.case_service import normalise_id
from app.services.evidence_pipeline import EvidencePipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cases", tags=["cases"])

IMAGE_TYPES = {"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"}


def iso(moment: Optional[datetime]) -> Optional[str]:
    if moment is None:
        return None
    if moment.tzinfo is None:  # SQLite returns naive datetimes; they are stored as UTC
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def item_type(extension: str) -> str:
    if extension in IMAGE_TYPES:
        return "image"
    return {"pdf": "pdf", "docx": "document", "txt": "text"}.get(extension, "file")


def anchor_info(latest: Optional[CaseRootRow]) -> dict:
    """Anchor state of the case's latest root: anchored, pending or disabled."""
    if latest is not None and latest.tx_hash:
        return {"status": "anchored", "tx_hash": latest.tx_hash,
                "block_number": latest.block_number, "root_index": latest.idx}
    if not anchoring_configured():
        return {"status": "disabled"}
    return {"status": "pending"}


def latest_root(session, case_id: str) -> Optional[CaseRootRow]:
    return session.execute(
        select(CaseRootRow).where(CaseRootRow.case_id == case_id)
        .order_by(CaseRootRow.idx.desc()).limit(1)
    ).scalar_one_or_none()


def _load(pipeline: EvidencePipeline, case_id: str, subject: str, kind: str) -> Optional[dict]:
    try:
        return pipeline.load_result(case_id, subject, kind)
    except LookupError:
        return None


def _classification(result: Optional[dict]) -> dict:
    if result is None:
        return {"status": "not_run"}
    return {
        "status": result.get("status"),
        "label": result.get("label"),
        "confidence": result.get("confidence"),
        "low_confidence": bool(result.get("low_confidence")),
        "language": result.get("language"),
        "doxxing_detected": bool((result.get("doxxing") or {}).get("detected")),
        "doxxing_types": list((result.get("doxxing") or {}).get("match_types") or []),
    }


def _forensics(result: Optional[dict], numbers: dict) -> dict:
    if result is None:
        return {"status": "not_applicable"}
    ela = result.get("ela")
    return {
        "status": "ok",
        "phash": (result.get("phash") or {}).get("value"),
        "similar_items": sorted(numbers.get(s.get("evidence_id"), 0)
                                for s in result.get("similar_evidence") or []),
        "ela_available": ela is not None,
        "ela_mean_error": ela.get("mean_error") if ela else None,
        "ela_p99_error": ela.get("p99_error") if ela else None,
        "notes": list(result.get("notes") or []),
    }


@router.get("")
def list_my_cases(user: CurrentUser = Depends(current_user),
                  runtime: Runtime = Depends(runtime_dependency)):
    with runtime.session_factory() as session:
        rows = session.execute(
            select(CaseRow).where(CaseRow.owner_id == user.id)
            .order_by(CaseRow.created_at.desc())
        ).scalars().all()
        cases = []
        for row in rows:
            count = session.execute(select(func.count()).select_from(EvidenceRow)
                                    .where(EvidenceRow.case_id == row.case_id)).scalar_one()
            severity = session.get(CaseSeverityRow, row.case_id)
            cases.append({
                "case_id": row.case_id, "created_at": iso(row.created_at),
                "status": row.status, "item_count": count,
                "severity_level": severity.level if severity else None,
                "anchor": anchor_info(latest_root(session, row.case_id)),
            })
    return {"cases": cases}


@router.get("/{case_id}")
def case_overview(case_id: str, user: CurrentUser = Depends(current_user),
                  runtime: Runtime = Depends(runtime_dependency)):
    with runtime.session_factory() as session:
        case_id = check_case_owner(session, case_id, user)
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        case = session.get(CaseRow, case_id)
        rows = session.execute(
            select(EvidenceRow).where(EvidenceRow.case_id == case_id)
            .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)
        ).scalars().all()
        numbers = {row.evidence_id: n for n, row in enumerate(rows, start=1)}
        items = []
        for row in rows:
            items.append({
                "item_number": numbers[row.evidence_id],
                "evidence_id": row.evidence_id,
                "type": item_type(row.extension),
                "extension": row.extension,
                "size_bytes": row.size_bytes,
                "created_at": iso(row.created_at),
                "sha256": row.sha256_original,
                "sha256_copy": row.sha256_copy,
                "ocr_status": row.ocr_status,
                "classification": _classification(
                    _load(pipeline, case_id, row.evidence_id, "classification")),
                "forensics": _forensics(
                    _load(pipeline, case_id, row.evidence_id, "forensics"), numbers),
            })
        severity = _load(pipeline, case_id, case_id, "severity")
        events = session.execute(select(func.count()).select_from(CustodyEventRow)
                                 .where(CustodyEventRow.case_id == case_id)).scalar_one()
        root = latest_root(session, case_id)
        check = pipeline.verify(case_id)
        return {
            "case_id": case_id,
            "created_at": iso(case.created_at),
            "status": case.status,
            "items": items,
            "severity": None if severity is None else {
                key: severity.get(key) for key in (
                    "level", "status", "provisional", "possible_level", "factors",
                    "rationale", "review_items", "notes", "limits", "disclaimer", "created_at")
            },
            "ledger": {
                "events": events,
                "latest_root": root.root if root else None,
                "roots": (root.idx + 1) if root else 0,
                "verified": bool(check.ok),
            },
            "anchor": anchor_info(root),
        }


@router.delete("/{case_id}")
def delete_case(case_id: str, user: CurrentUser = Depends(current_user),
                runtime: Runtime = Depends(runtime_dependency)):
    """Crypto-shred the case: destroy its key, unpin its files, delete its rows. Permanent.

    Roots already anchored on the chain stay there, but they are only hashes: without the key
    nothing they refer to can be decrypted.
    """
    with runtime.session_factory.begin() as session:
        case_id = check_case_owner(session, case_id, user)
        report = EvidencePipeline(session, runtime.kek, runtime.backend).delete_case(case_id)
    if report.unpin_failures:
        logger.warning("Case deleted; %d stored objects could not be unpinned.",
                       len(report.unpin_failures))
    return {"case_id": case_id, "deleted": True, "objects_released": len(report.cids),
            "unpin_failures": len(report.unpin_failures)}


@router.get("/{case_id}/evidence/{evidence_id}/ela",
            response_class=Response,
            responses={200: {"content": {"image/png": {}}}})
def ela_panel(case_id: str, evidence_id: str, user: CurrentUser = Depends(current_user),
              runtime: Runtime = Depends(runtime_dependency)):
    """The stored ELA panel (original | ELA | heatmap) of one JPEG item."""
    with runtime.session_factory() as session:
        case_id = check_case_owner(session, case_id, user)
        try:
            evidence_id = normalise_id(evidence_id, "evidence_id")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="evidence_id must be a valid UUID") \
                from exc
        row = session.get(EvidenceRow, evidence_id)
        if row is None or row.case_id != case_id:
            raise HTTPException(status_code=404, detail="Evidence item not found.")
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        try:
            png = pipeline.load_object(case_id, evidence_id, "ela_panel")
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="No ELA panel for this item.") from exc
    return Response(content=png, media_type="image/png")

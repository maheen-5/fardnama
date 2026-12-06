"""Timeline and report endpoints (Section 9).

    GET  /api/cases/{case_id}/timeline   custody events in order
    POST /api/cases/{case_id}/report     build, store and record the PDF report (needs consent)
    GET  /api/cases/{case_id}/report     download the latest stored PDF

``get_pipeline`` builds the pipeline from the environment (DATABASE_URL, the master key file, and
STORAGE_BACKEND). The upload-endpoint wiring should share one dependency like it; tests replace it
with ``app.dependency_overrides``. There is no user login in FYP-1, so these endpoints must only
be reachable from the trusted app (Section 11 adds access control).
"""
from __future__ import annotations

import functools
from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.config import get_settings
from app.database.connection import make_engine, make_session_factory
from app.services.case_crypto import MasterKey
from app.services.case_ledger import LedgerError
from app.services.case_service import CaseNotFoundError
from app.services.evidence_pipeline import EvidencePipeline
from app.services.report_service import generate_report, load_latest_report
from app.services.storage import LocalStorage
from app.services.timeline import timeline_payload

router = APIRouter(tags=["reports"])


class ReportRequest(BaseModel):
    consent: bool = False
    include_text: bool = False


@functools.lru_cache(maxsize=1)
def _factory():
    return make_session_factory(make_engine())


def _storage(local_dir):
    """Use the STORAGE_BACKEND switch (PR #27) when it is merged, otherwise local storage."""
    try:
        from app.services.storage_factory import build_storage
    except ImportError:
        return LocalStorage(local_dir)
    return build_storage(local_dir=local_dir)


def get_pipeline() -> Iterator[tuple]:
    """Yield (session, pipeline) inside one transaction (committed on success)."""
    try:
        factory = _factory()
        storage = _storage(get_settings().upload_dir)
        kek = MasterKey.from_file()
    except Exception as exc:  # no database, key or storage configured on this server
        raise HTTPException(status_code=503, detail="Reports are not configured on this server") \
            from exc
    with factory.begin() as session:
        yield session, EvidencePipeline(session, kek, storage)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail="Case not found")


@router.get("/cases/{case_id}/timeline")
def get_timeline(case_id: str, deps=Depends(get_pipeline)):
    _, pipeline = deps
    try:
        info = pipeline.cases.get_case(case_id)
    except CaseNotFoundError as exc:
        raise _not_found(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    return timeline_payload(info.case_id, pipeline.ledger.events_for_case(info.case_id))


@router.post("/cases/{case_id}/report", status_code=201)
def create_report(case_id: str, body: ReportRequest, deps=Depends(get_pipeline)):
    if not body.consent:
        raise HTTPException(status_code=400, detail="consent must be true")
    session, pipeline = deps
    try:
        report = generate_report(pipeline, session, case_id, include_text=body.include_text)
    except CaseNotFoundError as exc:
        raise _not_found(exc) from exc
    except (ValueError, LedgerError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "schema_version": "1.0",
        "case_id": report.data["case_id"],
        "report_sha256": report.recorded.obj.sha256,
        "size_bytes": report.recorded.obj.size_bytes,
        "generated_at": report.data["generated_at"],
        "severity_level": report.data["severity"]["level"],
        "text_included": report.data["text_included"],
        "disclaimer": report.data["disclaimer"],
    }


@router.get("/cases/{case_id}/report")
def download_report(case_id: str, deps=Depends(get_pipeline)):
    _, pipeline = deps
    try:
        pdf = load_latest_report(pipeline, case_id)
    except CaseNotFoundError as exc:
        raise _not_found(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="No report has been generated yet") from exc
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="fardnama-report.pdf"'})

"""Timeline and report endpoints (Section 9). Owner only: another user's case answers 404.

    GET  /api/cases/{case_id}/timeline   custody events in order
    POST /api/cases/{case_id}/report     build, store and record the PDF report (needs consent)
    GET  /api/cases/{case_id}/report     download the latest stored PDF

``get_pipeline`` opens one transaction on the shared runtime (app.runtime), the same wiring the
upload and summary endpoints use, so development mode (SQLite, local encrypted files) works end to
end. Tests replace it with ``app.dependency_overrides``.
"""
from __future__ import annotations

from typing import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.auth.deps import CurrentUser, check_case_owner, current_user
from app.runtime import Runtime, runtime_dependency
from app.services.case_ledger import LedgerError
from app.services.case_service import CaseNotFoundError
from app.services.evidence_pipeline import EvidencePipeline
from app.services.report_service import generate_report, load_latest_report
from app.services.timeline import timeline_payload

router = APIRouter(tags=["reports"])


class ReportRequest(BaseModel):
    consent: bool = False
    include_text: bool = False


def get_pipeline(runtime: Runtime = Depends(runtime_dependency)) -> Iterator[tuple]:
    """Yield (session, pipeline) inside one transaction (committed on success)."""
    with runtime.session_factory.begin() as session:
        yield session, EvidencePipeline(session, runtime.kek, runtime.backend)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail="Case not found")


@router.get("/cases/{case_id}/timeline")
def get_timeline(case_id: str, deps=Depends(get_pipeline),
                 user: CurrentUser = Depends(current_user)):
    session, pipeline = deps
    case_id = check_case_owner(session, case_id, user)
    try:
        info = pipeline.cases.get_case(case_id)
    except CaseNotFoundError as exc:
        raise _not_found(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    return timeline_payload(info.case_id, pipeline.ledger.events_for_case(info.case_id))


@router.post("/cases/{case_id}/report", status_code=201)
def create_report(case_id: str, body: ReportRequest, deps=Depends(get_pipeline),
                  user: CurrentUser = Depends(current_user)):
    session, pipeline = deps
    case_id = check_case_owner(session, case_id, user)
    if not body.consent:
        raise HTTPException(status_code=400, detail="consent must be true")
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
def download_report(case_id: str, deps=Depends(get_pipeline),
                    user: CurrentUser = Depends(current_user)):
    session, pipeline = deps
    case_id = check_case_owner(session, case_id, user)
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

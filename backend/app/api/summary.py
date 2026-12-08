"""SLM case summary endpoints (Section 15), shape in docs/interfaces.md section 3.

    POST /api/cases/{case_id}/summary   queue generation; 202 with status "pending"
    GET  /api/cases/{case_id}/summary   the job's state in this process, else the stored summary

One summary takes about 80 s on our hardware and the model must never run twice at once, so jobs
run in ONE background worker thread, one at a time, in the order they were requested. Each job
opens its own database session from the runtime and commits when summarize_case returns.

Job state (pending, failed) lives in an in-memory registry and is lost on restart. Ready summaries
are not kept there: summarize_case records them as a SUMMARY custody event, so GET reads them from
storage and they survive a restart.

Tests replace ``slm_client_factory`` (module attribute) with a fake and wait for the worker with
``wait_until_idle()``.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.runtime import Runtime, runtime_dependency
from app.services.case_service import CaseNotFoundError, normalise_id
from app.services.evidence_pipeline import EvidencePipeline
from app.services.slm_client import SLMClient, get_slm_client
from app.services.summarizer import DISCLAIMER, SCHEMA_VERSION, model_info, summarize_case

logger = logging.getLogger(__name__)

router = APIRouter(tags=["summary"])

NO_SUMMARY_DETAIL = "No summary has been requested for this case."

# Looked up when each job runs, so tests can monkeypatch it.
slm_client_factory: Callable[[], SLMClient] = get_slm_client

_lock = threading.Lock()
_idle = threading.Condition(_lock)
_jobs: dict = {}        # case_id -> section 3 object with status "pending" or "failed"
_outstanding = 0        # jobs queued or running
_queue: "queue.Queue" = queue.Queue()
_worker: Optional[threading.Thread] = None


def _pending(case_id: str, model: Optional[dict]) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": "pending",
        "summary": None,
        "evidence_used": [],
        "missing_info": [],
        "language": "en",
        "model": model,
        "generated_at": None,
        "error": None,
        "disclaimer": DISCLAIMER,
    }


def _run_job(runtime: Runtime, case_id: str) -> None:
    try:
        client = slm_client_factory()
        with runtime.session_factory.begin() as session:
            pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
            result = summarize_case(pipeline, case_id, client)
        # Committed: a ready summary is now in storage, so the registry forgets it.
        with _lock:
            if result["status"] == "ready":
                _jobs.pop(case_id, None)
            else:
                _jobs[case_id] = result
    except Exception:  # the worker must survive; never log evidence, only the failure
        logger.exception("Summary job failed for case %s", case_id)
        with _lock:
            failed = dict(_jobs.get(case_id) or _pending(case_id, None))
            failed.update(status="failed", error="summary job failed")
            _jobs[case_id] = failed


def _work() -> None:
    global _outstanding
    while True:
        runtime, case_id = _queue.get()
        try:
            _run_job(runtime, case_id)
        finally:
            with _idle:
                _outstanding -= 1
                _idle.notify_all()


def _enqueue(runtime: Runtime, case_id: str) -> dict:
    """Queue a job unless one is already pending for this case; return the job object."""
    global _outstanding, _worker
    model = model_info(slm_client_factory().model)  # builds the client; no network call
    with _lock:
        job = _jobs.get(case_id)
        if job is not None and job["status"] == "pending":
            return job
        job = _pending(case_id, model)
        _jobs[case_id] = job
        _outstanding += 1
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="slm-summary-worker", daemon=True)
            _worker.start()
    _queue.put((runtime, case_id))
    return job


def wait_until_idle(timeout: Optional[float] = None) -> bool:
    """Block until no job is queued or running. False if the timeout ran out first."""
    with _idle:
        return _idle.wait_for(lambda: _outstanding == 0, timeout)


def reset_jobs() -> None:
    """Forget finished job states (tests). Call only when the worker is idle."""
    with _lock:
        _jobs.clear()


def _check_case(runtime: Runtime, case_id: str) -> str:
    try:
        case_id = normalise_id(case_id, "case_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    with runtime.session_factory() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        try:
            return pipeline.cases.get_case(case_id).case_id
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Case not found.") from exc


@router.post("/cases/{case_id}/summary", status_code=202)
def request_summary(case_id: str, runtime: Runtime = Depends(runtime_dependency)):
    """Start generating the case summary. Poll GET until status is ready or failed."""
    case_id = _check_case(runtime, case_id)
    job = _enqueue(runtime, case_id)
    return JSONResponse(status_code=202, content=dict(job))


@router.get("/cases/{case_id}/summary")
def get_summary(case_id: str, runtime: Runtime = Depends(runtime_dependency)):
    """The pending or failed job in this process, otherwise the latest stored summary."""
    case_id = _check_case(runtime, case_id)
    with _lock:
        job = _jobs.get(case_id)
        if job is not None:
            return dict(job)
    with runtime.session_factory() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        try:
            stored = pipeline.load_result(case_id, case_id, "summary")
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=NO_SUMMARY_DETAIL) from exc
    stored["status"] = "ready"
    return stored

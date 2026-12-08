"""HTTP API and page of the Pipeline Inspector (mounted only when INSPECTOR_TOKEN is set)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app.inspector import TOKEN_ENV, bus, probes, runner, tests_runner

STATIC_DIR = Path(__file__).resolve().parent / "static"
SAMPLES_ENV = "INSPECTOR_SAMPLES_DIR"
DEFAULT_SAMPLES = Path(__file__).resolve().parent / "samples"
SAMPLE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".pdf", ".txt",
                     ".docx"}


def require_token(x_inspector_token: Optional[str] = Header(None),
                  token: Optional[str] = Query(None)) -> None:
    expected = os.getenv(TOKEN_ENV, "")
    given = x_inspector_token or token or ""
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Inspector token missing or wrong.")


router = APIRouter(prefix="/inspector", tags=["inspector"], dependencies=[Depends(require_token)])
page_router = APIRouter(include_in_schema=False)


@page_router.get("/inspector")
def inspector_page():
    return FileResponse(STATIC_DIR / "inspector.html", media_type="text/html")


def _samples_dir() -> Path:
    return Path(os.getenv(SAMPLES_ENV) or DEFAULT_SAMPLES)


def _sample_files() -> list:
    folder = _samples_dir()
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in SAMPLE_EXTENSIONS)


def _run_or_404(run_id: str) -> runner.Run:
    run = runner.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run


@router.get("/status")
def status():
    return probes.service_status()


@router.get("/steps")
def steps():
    return [{"id": s, **runner.STEP_INFO[s]} for s in runner.STEP_IDS]


@router.get("/samples")
def samples():
    notes = {}
    index = _samples_dir() / "SOURCES.md"
    if index.exists():
        for line in index.read_text(encoding="utf-8").splitlines():
            if line.startswith("|") and "|" in line[1:]:
                cells = [c.strip() for c in line.strip("|").split("|")]
                if len(cells) >= 2 and cells[0] and not cells[0].startswith(("-", "File")):
                    notes[cells[0].strip("`")] = cells[1]
    return [{"name": p.name, "size_bytes": p.stat().st_size, "note": notes.get(p.name, "")}
            for p in _sample_files()]


@router.post("/runs", status_code=201)
async def create_run(
    file: Optional[UploadFile] = File(None),
    sample: Optional[str] = Form(None),
    case_id: Optional[str] = Form(None),
    include_summary: bool = Form(True),
    include_tamper: bool = Form(True),
    mode: str = Form("step"),
    pace_ms: int = Form(900),
):
    if file is not None and file.filename:
        name = Path(file.filename).name
        data = await file.read(20 * 1024 * 1024)
    elif sample:
        match = next((p for p in _sample_files() if p.name == sample), None)
        if match is None:
            raise HTTPException(status_code=404, detail="Sample not found.")
        name, data = match.name, match.read_bytes()
    else:
        raise HTTPException(status_code=400, detail="Choose a file or a sample.")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")
    options = runner.RunOptions(filename=name, data=data, case_id=case_id or None,
                                include_summary=include_summary, include_tamper=include_tamper,
                                pace_ms=max(0, min(pace_ms, 5000)))
    run = runner.new_run(options, mode="auto" if mode == "auto" else "step")
    return run.meta()


@router.get("/runs")
def runs():
    return runner.list_runs()


@router.get("/runs/{run_id}")
def run_detail(run_id: str):
    run = _run_or_404(run_id)
    return {"meta": run.meta(), "events": run.events}


@router.post("/runs/{run_id}/{action}")
def control(run_id: str, action: str, step: Optional[str] = Query(None)):
    run = _run_or_404(run_id)
    if action == "next":
        run.next_step()
    elif action == "auto":
        run.run_to_end()
    elif action == "pause":
        run.pause()
    elif action == "stop":
        run.stop()
    elif action == "repeat":
        if step not in runner.STEP_INFO:
            raise HTTPException(status_code=422, detail="Unknown step.")
        return runner.repeat(run, step).meta()
    else:
        raise HTTPException(status_code=404, detail="Unknown action.")
    return run.meta()


@router.get("/runs/{run_id}/export")
def export(run_id: str):
    return _run_or_404(run_id).export()


@router.get("/cases")
def cases():
    from app.runtime import get_runtime

    return probes.recent_cases(get_runtime())


@router.get("/cases/{case_id}")
def case(case_id: str):
    from app.runtime import get_runtime
    from app.services.case_ledger import CaseLedger
    from app.services.case_service import CaseNotFoundError, normalise_id

    try:
        case_id = normalise_id(case_id, "case_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="case_id must be a valid UUID") from exc
    gateway, _ = runner._gateway()
    with get_runtime().session_factory() as session:
        try:
            return probes.case_snapshot(session, CaseLedger(session), case_id, gateway)
        except (CaseNotFoundError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Case not found.") from exc


@router.get("/tests")
def test_suites():
    return tests_runner.suites()


@router.post("/tests/{suite}", status_code=202)
def run_tests(suite: str):
    try:
        return {"test_id": tests_runner.start(suite)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/events")
def events(after: int = 0):
    return {"latest": bus.latest_seq(), "events": bus.events_after(after, limit=2000)}


@router.get("/stream")
def stream(after: int = 0):
    return StreamingResponse(bus.stream(after), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

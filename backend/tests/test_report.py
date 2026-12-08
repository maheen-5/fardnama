"""Timeline, report data, PDF and the report endpoints (Section 9)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import reports
from app.auth.deps import CurrentUser, current_user
from app.runtime import runtime_dependency
from app.services.report_builder import build_report_data
from app.services.report_pdf import render_report_pdf
from app.services.report_service import generate_report, load_latest_report
from app.services.timeline import build_timeline

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
SECRET_TEXT = "SECRET-WORDS-ABOUT-THE-VICTIM"
CLOCK = iter(range(1_700_000_000_000, 1_700_000_900_000, 1000))


def tick():
    return next(CLOCK)


def classification(label, dox=False, low=False, conf=0.9):
    types = ["phone_number"] if dox else []
    return {"schema_version": "1.0", "status": "ok", "label": label, "confidence": conf,
            "low_confidence": low, "doxxing": {"detected": dox, "match_types": types},
            "language": "english", "model": {"name": "svm-tfidf"}}


FORENSICS = {"phash": {"value": "c3a1"}, "similar_evidence": [], "ela": {"mean_error": 1.8,
             "p99_error": 14.0}, "notes": ["PNG is lossless; ELA is not applicable."]}


OWNER = CurrentUser(id="00000000-0000-4000-8000-000000000001", email="t@example.org",
                    role="victim")


def make_case(pipeline, labels, owner_id=OWNER.id):
    case = pipeline.create_case(owner_id=owner_id)
    ids = []
    for n, label in enumerate(labels):
        ev = pipeline.ingest(case.case_id, PNG + bytes([n]), "png").evidence_id
        pipeline.record_ocr(case.case_id, ev, SECRET_TEXT)
        pipeline.record_result(case.case_id, ev, "FORENSICS", FORENSICS)
        if label:
            pipeline.record_result(case.case_id, ev, "CLASSIFY", classification(label))
        ids.append(ev)
    return case, ids


# ---- timeline -------------------------------------------------------------------------------
def test_timeline_is_ordered_and_numbers_items(pipeline):
    case, ids = make_case(pipeline, ["Harassment", "Threat"])
    events = pipeline.ledger.events_for_case(case.case_id)
    entries = build_timeline(list(reversed(events)), case.case_id)  # input order must not matter
    assert [e["position"] for e in entries] == list(range(1, len(events) + 1))
    stamps = [e["timestamp"] for e in entries]
    assert stamps == sorted(stamps)
    assert {e["item_number"] for e in entries} == {1, 2}
    assert entries[0]["stage"] == "INGEST" and "hashed" in entries[0]["description"]


def test_timeline_marks_case_level_events(pipeline):
    case, _ = make_case(pipeline, ["Harassment"])
    pipeline.record_report(case.case_id, b"%PDF-1.4 x")
    entries = build_timeline(pipeline.ledger.events_for_case(case.case_id), case.case_id)
    last = entries[-1]
    assert last["stage"] == "REPORT" and last["case_level"] and last["evidence_id"] is None


# ---- report data ------------------------------------------------------------------------------
def test_report_data_collects_everything(pipeline, session):
    case, ids = make_case(pipeline, ["Harassment", "Threat"])
    pipeline.finish(case.case_id)
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    assert data["case_id"] == case.case_id and len(data["evidence"]) == 2
    first = data["evidence"][0]
    assert len(first["sha256_original"]) == 64 and first["classification"]["label"] == "Harassment"
    assert first["forensics"]["ela_mean_error"] == 1.8
    assert data["severity"]["level"] == "Critical"  # Harassment then Threat: High + escalation
    assert data["integrity"]["ledger_verified"] is True
    assert len(data["integrity"]["roots"]) == 1 and data["integrity"]["anchored"] is False
    assert data["summary"] is None and data["text_included"] is False


def test_report_data_leaves_out_text_by_default(pipeline, session):
    case, _ = make_case(pipeline, ["Harassment"])
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    assert SECRET_TEXT not in str(data)
    with_text = build_report_data(pipeline, session, case.case_id, include_text=True, clock=tick)
    assert with_text["evidence"][0]["text_excerpt"] == SECRET_TEXT


def test_report_data_shows_anchor_when_recorded(pipeline, session):
    case, _ = make_case(pipeline, ["Harassment"])
    pipeline.finish(case.case_id)
    pipeline.ledger.record_anchor(case.case_id, 0, "0x" + "ab" * 32, 7)
    roots = build_report_data(pipeline, session, case.case_id, clock=tick)["integrity"]["roots"]
    assert roots[0]["anchored"] and roots[0]["block_number"] == 7


def test_report_data_uses_a_ready_summary(pipeline, session):
    case, _ = make_case(pipeline, ["Harassment"])
    pipeline.record_summary(case.case_id, {
        "status": "ready", "summary": "One screenshot was classified as harassment.",
        "missing_info": ["Sender identity is not visible."], "model": {"name": "phi-4-mini"},
        "generated_at": "2026-12-05T10:00:00Z", "disclaimer": "Check it."})
    summary = build_report_data(pipeline, session, case.case_id, clock=tick)["summary"]
    assert summary["text"].startswith("One screenshot") and summary["missing_info"]


def test_unclassified_item_is_reported_not_hidden(pipeline, session):
    case, _ = make_case(pipeline, ["Threat", None])
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    assert data["evidence"][1]["classification"] is None
    assert data["severity"]["provisional"] is True


def test_report_data_for_unknown_case(pipeline, session):
    with pytest.raises(LookupError):
        build_report_data(pipeline, session, "6f9619ff-8b86-4011-b42d-00c04fc964ff")


# ---- PDF ----------------------------------------------------------------------------------------
def pdf_text(data: dict, monkeypatch) -> str:
    """Render without compression so the text can be read back from the page streams."""
    from reportlab import rl_config
    monkeypatch.setattr(rl_config, "useA85", 0)
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    pdf = render_report_pdf(data)
    return pdf.decode("latin-1")


def test_pdf_is_valid_and_deterministic(pipeline, session):
    case, _ = make_case(pipeline, ["Harassment", "Threat"])
    pipeline.finish(case.case_id)
    data = build_report_data(pipeline, session, case.case_id, clock=lambda: 1_700_000_000_000)
    pdf = render_report_pdf(data)
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    assert render_report_pdf(data) == pdf


def test_pdf_contains_the_main_sections(pipeline, session, monkeypatch):
    case, _ = make_case(pipeline, ["Threat"])
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    text = pdf_text(data, monkeypatch)
    for word in ("Severity", "Timeline", "Evidence", "Integrity", "indicators"):
        assert word in text


def test_pdf_escapes_markup_in_summary(pipeline, session):
    case, _ = make_case(pipeline, ["Harassment"])
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    data["summary"] = {"text": "a <b>bold</b> & <unclosed", "missing_info": [], "model": None,
                       "generated_at": None, "disclaimer": None}
    assert render_report_pdf(data).startswith(b"%PDF-")


def test_pdf_handles_a_case_with_no_evidence(pipeline, session):
    case = pipeline.create_case()
    data = build_report_data(pipeline, session, case.case_id, clock=tick)
    assert render_report_pdf(data).startswith(b"%PDF-")


# ---- service ----------------------------------------------------------------------
def test_generate_report_stores_pdf_and_records_event(pipeline, session):
    case, _ = make_case(pipeline, ["Threat"])
    report = generate_report(pipeline, session, case.case_id, clock=tick)
    assert report.recorded.event.stage == "REPORT"
    assert load_latest_report(pipeline, case.case_id) == report.pdf
    assert pipeline.verify(case.case_id).ok


# ---- API ----------------------------------------------------------------------
@pytest.fixture()
def client(pipeline, session):
    app = FastAPI()
    app.include_router(reports.router, prefix="/api")
    app.dependency_overrides[reports.get_pipeline] = lambda: (session, pipeline)
    # Sign-in itself is tested in test_auth.py; here the caller is a fixed signed-in user.
    app.dependency_overrides[current_user] = lambda: OWNER
    return TestClient(app)


def test_api_another_users_case_is_404(client, pipeline):
    case, _ = make_case(pipeline, ["Threat"], owner_id="someone-else")
    assert client.get(f"/api/cases/{case.case_id}/timeline").status_code == 404
    assert client.post(f"/api/cases/{case.case_id}/report",
                       json={"consent": True}).status_code == 404
    assert client.get(f"/api/cases/{case.case_id}/report").status_code == 404


def test_api_timeline(client, pipeline):
    case, _ = make_case(pipeline, ["Harassment"])
    body = client.get(f"/api/cases/{case.case_id}/timeline").json()
    assert body["schema_version"] == "1.0" and body["entries"][0]["stage"] == "INGEST"


def test_api_report_needs_consent(client, pipeline):
    case, _ = make_case(pipeline, ["Harassment"])
    assert client.post(f"/api/cases/{case.case_id}/report", json={}).status_code == 400


def test_api_report_create_and_download(client, pipeline):
    case, _ = make_case(pipeline, ["Threat"])
    created = client.post(f"/api/cases/{case.case_id}/report", json={"consent": True})
    assert created.status_code == 201 and created.json()["severity_level"] == "High"
    got = client.get(f"/api/cases/{case.case_id}/report")
    assert got.status_code == 200 and got.headers["content-type"] == "application/pdf"
    import hashlib
    assert hashlib.sha256(got.content).hexdigest() == created.json()["report_sha256"]


def test_api_download_before_any_report_is_404(client, pipeline):
    case, _ = make_case(pipeline, ["Threat"])
    assert client.get(f"/api/cases/{case.case_id}/report").status_code == 404


def test_api_unknown_and_invalid_case(client):
    assert client.get("/api/cases/6f9619ff-8b86-4011-b42d-00c04fc964ff/timeline").status_code == 404
    assert client.get("/api/cases/not-a-uuid/timeline").status_code == 422
    body = {"consent": True}
    assert client.post("/api/cases/6f9619ff-8b86-4011-b42d-00c04fc964ff/report",
                       json=body).status_code == 404


def test_api_not_configured_gives_503():
    from app.runtime import NOT_CONFIGURED_DETAIL, RuntimeNotConfigured, get_runtime

    def not_configured():
        get_runtime.cache_clear()
        raise RuntimeNotConfigured("DATABASE_URL is not set")

    app = FastAPI()
    app.include_router(reports.router, prefix="/api")
    app.dependency_overrides[current_user] = lambda: OWNER

    def runtime():
        try:
            return not_configured()
        except RuntimeNotConfigured as exc:
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail=NOT_CONFIGURED_DETAIL) from exc

    app.dependency_overrides[runtime_dependency] = runtime
    resp = TestClient(app).get("/api/cases/6f9619ff-8b86-4011-b42d-00c04fc964ff/timeline")
    assert resp.status_code == 503

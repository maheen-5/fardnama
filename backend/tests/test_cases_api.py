"""Case endpoints, ownership, the operator console API and pasted-text evidence."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from app.api import evidence as evidence_api
from app.database.orm import CaseKeyRow, CaseRow, EvidenceRow
from app.main import app
from conftest import sign_in

SECRET_TEXT = "tujhe maar dunga SECRET-VICTIM-WORDS"


@pytest.fixture()
def client(app_runtime, use_tiny_model, monkeypatch):
    monkeypatch.setattr(evidence_api, "extract_text_from_image_bytes", lambda data: SECRET_TEXT)
    return TestClient(app)


@pytest.fixture()
def victim(client):
    return sign_in(client)


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "gray").save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def upload(client, headers, name="shot.jpg", raw=None, case_id=None):
    data = {"consent": "true"}
    if case_id:
        data["case_id"] = case_id
    resp = client.post("/api/evidence/upload", data=data,
                       files={"file": (name, raw if raw is not None else _jpeg())},
                       headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def paste(client, headers, text=SECRET_TEXT, **extra):
    return client.post("/api/evidence/text", json={"text": text, "consent": True, **extra},
                       headers=headers)


# ---- pasted text --------------------------------------------------------------------------
def test_pasted_text_goes_through_the_pipeline(client, victim):
    headers, _ = victim
    resp = paste(client, headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["ocr_status"] == "completed" and body["extracted_text"] == SECRET_TEXT
    assert body["classification"]["status"] == "ok"
    assert body["ledger"]["verified"] and body["ledger"]["events"] == 5
    second = paste(client, headers, text="kal milte hain", case_id=body["case_id"]).json()
    assert second["case_id"] == body["case_id"]


def test_pasted_text_needs_consent_text_and_a_size_limit(client, victim, monkeypatch):
    headers, _ = victim
    no_consent = client.post("/api/evidence/text", json={"text": "hi", "consent": False},
                             headers=headers)
    assert no_consent.status_code == 400
    assert paste(client, headers, text="   ").status_code == 400
    monkeypatch.setattr(evidence_api, "MAX_TEXT_CHARS", 10)
    assert paste(client, headers, text="x" * 11).status_code == 413


# ---- my cases -----------------------------------------------------------------------------
def test_list_and_overview_of_my_case(client, victim):
    headers, _ = victim
    first = upload(client, headers)
    upload(client, headers, case_id=first["case_id"])
    paste(client, headers, case_id=first["case_id"])

    cases = client.get("/api/cases", headers=headers).json()["cases"]
    assert [c["case_id"] for c in cases] == [first["case_id"]]
    assert cases[0]["item_count"] == 3 and cases[0]["anchor"] == {"status": "disabled"}

    body = client.get(f"/api/cases/{first['case_id']}", headers=headers).json()
    assert [i["item_number"] for i in body["items"]] == [1, 2, 3]
    one, two, text = body["items"]
    assert one["type"] == "image" and one["sha256"] == first["sha256"]
    assert one["forensics"]["ela_available"] is True
    assert two["forensics"]["similar_items"] == [1]  # same picture as item 1
    assert text["type"] == "text" and text["forensics"]["status"] == "not_applicable"
    assert one["classification"]["status"] == "ok"
    assert body["severity"]["level"] in {None, "Low", "Medium", "High", "Critical"}
    assert body["ledger"]["verified"] is True and len(body["ledger"]["latest_root"]) == 64
    assert SECRET_TEXT not in json.dumps(body)  # extracted text is never in the overview


def test_ela_panel_is_served_to_the_owner(client, victim):
    headers, _ = victim
    item = upload(client, headers)
    resp = client.get(f"/api/cases/{item['case_id']}/evidence/{item['evidence_id']}/ela",
                      headers=headers)
    assert resp.status_code == 200 and resp.headers["content-type"] == "image/png"
    assert resp.content.startswith(b"\x89PNG")
    text = paste(client, headers, case_id=item["case_id"]).json()
    none = client.get(f"/api/cases/{item['case_id']}/evidence/{text['evidence_id']}/ela",
                      headers=headers)
    assert none.status_code == 404


def test_delete_crypto_shreds_the_case(client, victim, app_runtime):
    headers, _ = victim
    item = upload(client, headers)
    resp = client.delete(f"/api/cases/{item['case_id']}", headers=headers)
    assert resp.status_code == 200 and resp.json()["deleted"] is True
    with app_runtime.session_factory() as session:
        for model in (CaseRow, CaseKeyRow, EvidenceRow):
            assert session.execute(select(func.count()).select_from(model)).scalar_one() == 0
    assert client.get(f"/api/cases/{item['case_id']}", headers=headers).status_code == 404
    assert client.get("/api/cases", headers=headers).json()["cases"] == []


# ---- ownership ----------------------------------------------------------------------------
def test_victim_a_cannot_reach_victim_b_case(client, victim):
    a_headers, _ = victim
    b_headers, _ = sign_in(client)
    item = upload(client, a_headers)
    case, ev = item["case_id"], item["evidence_id"]
    attempts = [
        ("GET", f"/api/cases/{case}"), ("DELETE", f"/api/cases/{case}"),
        ("GET", f"/api/cases/{case}/evidence/{ev}/ela"),
        ("GET", f"/api/cases/{case}/timeline"), ("GET", f"/api/cases/{case}/report"),
        ("GET", f"/api/cases/{case}/summary"), ("POST", f"/api/cases/{case}/summary"),
    ]
    for method, url in attempts:
        assert client.request(method, url, headers=b_headers).status_code == 404, url
    assert client.post(f"/api/cases/{case}/report", json={"consent": True},
                       headers=b_headers).status_code == 404
    assert client.post("/api/evidence/upload", data={"consent": "true", "case_id": case},
                       files={"file": ("x.jpg", _jpeg())}, headers=b_headers).status_code == 404
    assert paste(client, b_headers, case_id=case).status_code == 404
    assert client.get("/api/cases", headers=b_headers).json()["cases"] == []
    # ...and A still has everything
    assert client.get(f"/api/cases/{case}", headers=a_headers).status_code == 200


def test_an_admin_cannot_use_victim_routes_on_someone_elses_case(client, victim):
    item = upload(client, victim[0])
    admin_headers, _ = sign_in(client, role="admin")
    assert client.get(f"/api/cases/{item['case_id']}", headers=admin_headers).status_code == 404
    assert client.get(f"/api/cases/{item['case_id']}/timeline",
                      headers=admin_headers).status_code == 404


# ---- operator console ---------------------------------------------------------------------
def test_admin_console_shows_integrity_metadata_only(client, victim):
    headers, user = victim
    item = upload(client, headers)
    paste(client, headers, case_id=item["case_id"])
    client.post(f"/api/cases/{item['case_id']}/report", json={"consent": True,
                                                              "include_text": True},
                headers=headers)
    admin_headers, _ = sign_in(client, role="admin")

    cases = client.get("/api/admin/cases", headers=admin_headers).json()
    assert cases["note"].startswith("Operator view")
    row = cases["cases"][0]
    assert row["item_count"] == 2 and len(row["owner"]) == 8
    assert user["email"] not in json.dumps(cases) and user["id"] not in json.dumps(cases)

    pipeline = client.get(f"/api/admin/cases/{item['case_id']}/pipeline",
                          headers=admin_headers).json()
    events = pipeline["events"]
    assert [e["case_seq"] for e in events] == list(range(1, len(events) + 1))
    for prev, nxt in zip(events, events[1:]):
        if prev["subject"] == nxt["subject"]:
            assert nxt["prev_entry_hash"] == prev["entry_hash"]  # the chain is visible
    assert pipeline["items"][0]["cid_original"] and pipeline["roots"]
    assert {o["kind"] for o in pipeline["objects"]} >= {"ocr_text", "classification", "report"}

    verify = client.post(f"/api/admin/cases/{item['case_id']}/verify",
                         headers=admin_headers).json()
    assert verify["ok"] is True and verify["events_checked"] == len(events)
    chain = client.post(f"/api/admin/cases/{item['case_id']}/verify-chain",
                        headers=admin_headers).json()
    assert chain["status"] == "disabled"

    health = client.get("/api/admin/health", headers=admin_headers).json()
    assert set(health) == {"database", "ipfs", "chain", "ocr", "classifier", "slm"}
    assert health["database"]["ok"] is True and health["chain"]["status"] == "disabled"

    everything = json.dumps([cases, pipeline, verify, chain, health])
    for secret in (SECRET_TEXT, "SECRET-VICTIM-WORDS", "Threat", "Harassment", "Neutral",
                   user["email"], "%PDF"):
        assert secret not in everything
    assert "fardnama-data" not in everything and "joblib" not in everything  # no paths


def test_admin_verify_finds_a_tampered_ledger(client, victim, app_runtime):
    from sqlalchemy import text

    item = upload(client, victim[0])
    admin_headers, _ = sign_in(client, role="admin")
    with app_runtime.session_factory.begin() as session:  # an insider edits the database
        session.execute(text("UPDATE custody_events SET output_hash = :h WHERE case_seq = 1"),
                        {"h": "0" * 64})
    verify = client.post(f"/api/admin/cases/{item['case_id']}/verify",
                         headers=admin_headers).json()
    assert verify["ok"] is False and verify["problems"]


def test_admin_unknown_case_is_404(client):
    admin_headers, _ = sign_in(client, role="admin")
    url = "/api/admin/cases/6f9619ff-8b86-4011-b42d-00c04fc964ff/pipeline"
    assert client.get(url, headers=admin_headers).status_code == 404

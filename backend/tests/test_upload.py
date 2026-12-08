"""Tests for the evidence upload endpoint, wired to the evidence pipeline.

Each test gets a runtime on SQLite (and PostgreSQL when TEST_DATABASE_URL is set) with the evidence
stored as ciphertext in a temporary folder.
"""
import io
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select

from app import runtime as runtime_module
from app.api import evidence as evidence_api
from app.database.orm import CaseRow, EvidenceRow, ResultObjectRow
from app.main import app
from app.runtime import Runtime, RuntimeNotConfigured, runtime_dependency
from app.services.classifier_model import ClassifierUnavailable
from app.services.evidence_pipeline import EvidencePipeline
from app.services.storage import LocalStorage
from conftest import sign_in

client = TestClient(app)


@pytest.fixture(autouse=True)
def runtime(factory, kek, tmp_path):
    """Replace the real runtime with a test one for every test in this file."""
    backend = LocalStorage(tmp_path)
    app.dependency_overrides[runtime_dependency] = lambda: Runtime(
        session_factory=factory, kek=kek, backend=backend, mode="test")
    yield Runtime(session_factory=factory, kek=kek, backend=backend, mode="test")
    app.dependency_overrides.pop(runtime_dependency, None)


@pytest.fixture(autouse=True)
def signed_in(runtime):
    """Every request in this file is made by a signed-in victim."""
    headers, user = sign_in(client)
    client.headers.update(headers)
    yield user
    client.headers.pop("Authorization", None)


@pytest.fixture()
def fake_ocr(monkeypatch):
    monkeypatch.setattr(
        evidence_api, "extract_text_from_image_bytes", lambda data: "tujhe maar dunga")


def _png_bytes(colour="white", size=(100, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def _jpeg_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), "gray").save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def _upload(name, raw, **extra):
    data = {"consent": "true", **extra}
    return client.post("/api/evidence/upload", data=data, files={"file": (name, raw)})


def _count(runtime, model):
    with runtime.session_factory() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


def _stored_files(tmp_path):
    return [path for path in tmp_path.iterdir() if path.is_file()]


def test_upload_rejects_unsupported_file_type():
    response = _upload("payload.exe", b"not an allowed type")
    assert response.status_code == 415


def test_upload_requires_consent():
    response = client.post(
        "/api/evidence/upload",
        data={"consent": "false"},
        files={"file": ("note.txt", b"sample text", "text/plain")},
    )
    assert response.status_code == 400


def test_upload_image_runs_the_whole_pipeline(runtime, tmp_path, use_tiny_model, fake_ocr):
    raw = _png_bytes()
    response = _upload("sample.png", raw)
    assert response.status_code == 201

    body = response.json()
    assert body["sha256"] == sha256(raw).hexdigest()
    assert body["sha256_copy"] == body["sha256"]  # the working copy is an exact copy
    assert body["extracted_text"] == "tujhe maar dunga"
    assert body["ocr_status"] == "completed"
    assert body["classification"]["status"] == "ok"
    assert body["classification"]["label"] in {"Threat", "Hate_speech", "Harassment", "Neutral"}
    assert body["forensics"]["status"] == "ok"
    assert body["forensics"]["ela_available"] is False  # PNG is lossless
    assert body["ledger"]["verified"] is True
    assert body["ledger"]["events"] == 6  # INGEST, COPY, STORE, OCR, CLASSIFY, FORENSICS
    assert len(body["ledger"]["root"]) == 64
    assert body["severity"]["status"]

    # What reached storage is ciphertext, and the original can be recovered and verified.
    assert _stored_files(tmp_path)
    assert all(raw not in path.read_bytes() for path in _stored_files(tmp_path))
    with runtime.session_factory() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        recovered = pipeline.load_evidence(body["case_id"], body["evidence_id"], "original")
    assert recovered == raw


def test_second_upload_joins_the_case_and_finds_the_duplicate(
        runtime, use_tiny_model, fake_ocr):
    first = _upload("one.png", _png_bytes()).json()
    second = _upload("two.png", _png_bytes(), case_id=first["case_id"]).json()
    assert second["case_id"] == first["case_id"]
    assert second["evidence_id"] != first["evidence_id"]
    assert second["forensics"]["similar_evidence"] == 1
    assert second["ledger"]["events"] == 12
    assert second["ledger"]["verified"] is True
    assert _count(runtime, CaseRow) == 1
    assert _count(runtime, EvidenceRow) == 2


def test_jpeg_gets_an_ela_panel_stored(runtime, use_tiny_model, fake_ocr):
    body = _upload("photo.jpg", _jpeg_bytes()).json()
    assert body["forensics"]["ela_available"] is True
    with runtime.session_factory() as session:
        kinds = session.execute(select(ResultObjectRow.kind)).scalars().all()
    assert "ela_panel" in kinds


def test_unknown_case_is_404_and_nothing_is_stored(runtime, tmp_path, fake_ocr):
    response = _upload("a.png", _png_bytes(), case_id="11111111-1111-4111-8111-111111111111")
    assert response.status_code == 404
    assert _count(runtime, CaseRow) == 0
    assert _stored_files(tmp_path) == []


def test_invalid_case_id_is_422(runtime, fake_ocr):
    response = _upload("a.png", _png_bytes(), case_id="not-a-uuid")
    assert response.status_code == 422
    assert _count(runtime, CaseRow) == 0


def test_text_file_is_stored_encrypted_read_and_classified(runtime, tmp_path, use_tiny_model):
    raw = b"a plain text evidence note: tujhe maar dunga"
    response = _upload("note.txt", raw)
    assert response.status_code == 201

    body = response.json()
    assert body["sha256"] == sha256(raw).hexdigest()
    assert body["ocr_status"] == "completed"
    assert body["extracted_text"] == raw.decode()
    assert body["classification"]["status"] == "ok"
    assert body["forensics"] == {"status": "not_applicable"}
    assert body["ledger"]["events"] == 5  # INGEST, COPY, STORE, OCR, CLASSIFY
    assert all(raw not in path.read_bytes() for path in _stored_files(tmp_path))


def test_missing_classifier_does_not_fail_the_upload(
        runtime, monkeypatch, fake_ocr):
    def unavailable(text):
        raise ClassifierUnavailable("model file missing")

    monkeypatch.setattr(evidence_api, "classify_text", unavailable)
    response = _upload("sample.png", _png_bytes())
    assert response.status_code == 201
    body = response.json()
    assert body["classification"] == {"status": "unavailable"}
    assert body["ledger"]["events"] == 5  # no CLASSIFY event was invented
    assert body["ledger"]["verified"] is True


def test_failure_after_ingest_rolls_the_database_back(
        runtime, monkeypatch, fake_ocr, use_tiny_model):
    def boom(*args, **kwargs):
        raise RuntimeError("forensics crashed")

    monkeypatch.setattr(evidence_api, "analyse_image", boom)
    failing = TestClient(app, raise_server_exceptions=False, headers=dict(client.headers))
    response = failing.post(
        "/api/evidence/upload",
        data={"consent": "true"},
        files={"file": ("sample.png", _png_bytes())},
    )
    assert response.status_code == 500
    assert _count(runtime, CaseRow) == 0
    assert _count(runtime, EvidenceRow) == 0


def test_upload_corrupt_image_returns_400(runtime, tmp_path):
    response = _upload("broken.png", b"this is not a png")
    assert response.status_code == 400
    assert "decoded" in response.json()["detail"]
    assert _stored_files(tmp_path) == []
    assert _count(runtime, CaseRow) == 0


def test_upload_empty_file_returns_400():
    assert _upload("empty.txt", b"").status_code == 400


def test_upload_oversize_file_returns_413(monkeypatch):
    monkeypatch.setattr(evidence_api, "MAX_UPLOAD_BYTES", 10)
    assert _upload("big.txt", b"x" * 11).status_code == 413


def test_missing_tesseract_is_503_not_a_decode_error(runtime, tmp_path, monkeypatch):
    """A valid PNG must not be reported as undecodable when Tesseract is missing."""
    monkeypatch.setenv("TESSERACT_CMD", "/definitely/not/here/tesseract")
    response = _upload("valid.png", _png_bytes())
    assert response.status_code == 503
    assert "Tesseract" in response.json()["detail"]
    assert _stored_files(tmp_path) == []
    assert _count(runtime, CaseRow) == 0


def test_upload_rejects_too_many_pixels(runtime, tmp_path, monkeypatch):
    monkeypatch.setattr(evidence_api, "MAX_IMAGE_PIXELS", 100)
    response = _upload("bomb.png", _png_bytes(size=(20, 20)))
    assert response.status_code == 413
    assert response.json()["detail"] == "Image exceeds the pixel limit"
    assert _stored_files(tmp_path) == []
    assert _count(runtime, CaseRow) == 0


def test_unconfigured_server_answers_503(monkeypatch):
    app.dependency_overrides.pop(runtime_dependency, None)

    def not_configured():
        raise RuntimeNotConfigured("DATABASE_URL is not set")

    monkeypatch.setattr(runtime_module, "get_runtime", not_configured)
    response = _upload("note.txt", b"text")
    assert response.status_code == 503
    assert response.json()["detail"] == runtime_module.NOT_CONFIGURED_DETAIL

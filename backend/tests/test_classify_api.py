"""API tests for POST /api/classify (app/api/classify.py), using the tiny model from conftest.py."""
import pytest
from fastapi.testclient import TestClient

from app.api import classify as classify_api
from app.main import app
from conftest import sign_in

client = TestClient(app)


@pytest.fixture(autouse=True)
def signed_in(app_runtime):
    """Every request in this file is made by a signed-in user (test runtime from conftest)."""
    headers, user = sign_in(client)
    client.headers.update(headers)
    yield user
    client.headers.pop("Authorization", None)


def post(body):
    return client.post("/api/classify", json=body)


def test_classifies_with_consent(use_tiny_model):
    resp = post({"text": "tujhe maar dunga", "consent": True})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok" and body["label"] in {"Threat", "Hate_speech", "Harassment",
                                                        "Neutral"}
    assert body["model"]["version"] == "v2"


def test_empty_text_is_200_and_skipped(use_tiny_model):
    resp = post({"text": "   ", "consent": True})
    assert resp.status_code == 200 and resp.json()["status"] == "skipped_empty_text"


@pytest.mark.parametrize("body", [
    {"text": "tujhe maar dunga"},                    # consent missing
    {"text": "tujhe maar dunga", "consent": False},
])
def test_consent_is_required(use_tiny_model, body):
    resp = post(body)
    assert resp.status_code == 400
    assert "consent" in resp.json()["detail"].lower()


@pytest.mark.parametrize("body", [
    {"consent": True},                               # text missing
    {"text": 123, "consent": True},                  # text not a string
    {"text": ["a", "b"], "consent": True},
])
def test_invalid_body_is_422(use_tiny_model, body):
    assert post(body).status_code == 422


def test_text_over_the_limit_is_413(use_tiny_model, monkeypatch):
    monkeypatch.setattr(classify_api, "MAX_TEXT_CHARS", 10)
    resp = post({"text": "x" * 11, "consent": True})
    assert resp.status_code == 413


def test_missing_model_is_503_without_leaking_the_path(monkeypatch, tmp_path):
    from app.services.classifier_model import reset_classifier_cache
    secret_path = tmp_path / "secret-location" / "model.joblib"
    monkeypatch.setenv("FARDNAMA_CLASSIFIER_MODEL", str(secret_path))
    reset_classifier_cache()
    try:
        resp = post({"text": "tujhe maar dunga", "consent": True})
    finally:
        reset_classifier_cache()
    assert resp.status_code == 503
    assert "secret-location" not in resp.text and str(tmp_path) not in resp.text


def test_endpoint_is_listed_in_the_api_docs():
    assert "/api/classify" in client.get("/openapi.json").json()["paths"]

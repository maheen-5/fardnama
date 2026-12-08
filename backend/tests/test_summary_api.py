"""Summary endpoints: POST queues a job, one worker runs it, GET reports it (no Ollama needed)."""
import threading
import uuid
from typing import Optional, Sequence

import pytest
from fastapi.testclient import TestClient

from sqlalchemy import select

from app.api import summary as summary_api
from app.database.orm import UserRow
from app.main import app
from app.runtime import Runtime, runtime_dependency
from app.services.evidence_pipeline import EvidencePipeline
from app.services.slm_client import SLMResult, SLMUnavailable
from app.services.storage import LocalStorage
from app.services.summarizer import DISCLAIMER
from conftest import sign_in

MODEL_TAG = "phi4-mini:3.8b-q4_K_M"
ANSWER = ("SUMMARY: Item 1 was classified as Harassment.\n"
          "MISSING INFORMATION:\n- Sender identity is not visible.")
SHAPE = {"schema_version", "case_id", "status", "summary", "evidence_used", "missing_info",
         "language", "model", "generated_at", "error", "disclaimer"}
WAIT = 10  # seconds; only reached if the worker is broken


class FakeClient:
    """Follows the SLMClient protocol. ``gate`` (an Event) holds generate() until it is set."""

    def __init__(self, text: str = ANSWER, error: Optional[Exception] = None,
                 gate: Optional[threading.Event] = None):
        self.model = MODEL_TAG
        self.text, self.error, self.gate = text, error, gate
        self.started = threading.Event()
        self.calls = 0

    def generate(self, prompt: str, *, system: Optional[str] = None, max_tokens: int = 256,
                 stop: Optional[Sequence[str]] = None) -> SLMResult:
        self.calls += 1
        self.started.set()
        if self.gate is not None:
            assert self.gate.wait(WAIT), "test never released the fake model"
        if self.error is not None:
            raise self.error
        return SLMResult(text=self.text, model=self.model, prompt_tokens=1, output_tokens=1,
                         load_seconds=0.0, prompt_seconds=0.0, output_seconds=0.0,
                         total_seconds=0.0, done_reason="stop")


@pytest.fixture()
def runtime(factory, kek, tmp_path):
    rt = Runtime(session_factory=factory, kek=kek, backend=LocalStorage(tmp_path), mode="test")
    app.dependency_overrides[runtime_dependency] = lambda: rt
    summary_api.reset_jobs()
    yield rt
    assert summary_api.wait_until_idle(WAIT)
    summary_api.reset_jobs()
    app.dependency_overrides.pop(runtime_dependency, None)


@pytest.fixture()
def fake(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(summary_api, "slm_client_factory", lambda: client)
    return client


@pytest.fixture()
def http(runtime):
    """A client signed in as the (only) victim of the test; make_case gives that user the case."""
    client = TestClient(app)
    client.headers.update(sign_in(client)[0])
    return client


def make_case(runtime, with_evidence=True) -> str:
    with runtime.session_factory.begin() as session:
        owner = session.execute(select(UserRow.id)).scalar_one()
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        case_id = pipeline.create_case(owner_id=owner).case_id
        if with_evidence:
            ing = pipeline.ingest(case_id, b"\x89PNG screenshot", "png")
            pipeline.record_ocr(case_id, ing.evidence_id, "tu pagal hai")
            pipeline.record_result(case_id, ing.evidence_id, "CLASSIFY", {
                "status": "ok", "label": "Harassment", "confidence": 0.82,
                "low_confidence": False, "doxxing": {"detected": False, "match_types": []},
                "model": {"name": "svm-tfidf"}})
    return case_id


def url(case_id) -> str:
    return f"/api/cases/{case_id}/summary"


def test_post_gives_202_pending_then_get_gives_ready(runtime, fake, http):
    case_id = make_case(runtime)
    resp = http.post(url(case_id))
    assert resp.status_code == 202
    body = resp.json()
    assert set(body) == SHAPE
    assert body["status"] == "pending" and body["summary"] is None
    assert body["case_id"] == case_id and body["error"] is None
    assert body["model"] == {"name": MODEL_TAG, "quantisation": "q4",
                             "prompt_version": "summarizer-v1"}

    assert summary_api.wait_until_idle(WAIT)
    resp = http.get(url(case_id))
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == SHAPE
    assert body["status"] == "ready"
    assert body["summary"] == "Item 1 was classified as Harassment."
    assert body["missing_info"] == ["Sender identity is not visible."]
    assert len(body["evidence_used"]) == 1
    assert body["language"] == "en" and body["error"] is None
    assert body["generated_at"].endswith("Z")
    assert body["disclaimer"] == DISCLAIMER
    assert fake.calls == 1


def test_ready_summary_is_stored_and_survives_a_restart(runtime, fake, http):
    case_id = make_case(runtime)
    http.post(url(case_id))
    assert summary_api.wait_until_idle(WAIT)
    summary_api.reset_jobs()  # what a restart does to the in-memory registry
    body = http.get(url(case_id)).json()
    assert body["status"] == "ready" and body["summary"]
    with runtime.session_factory() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        assert pipeline.ledger.events_for_case(case_id)[-1].stage == "SUMMARY"


def test_post_while_pending_returns_the_same_job(runtime, monkeypatch, http):
    gate = threading.Event()
    client = FakeClient(gate=gate)
    monkeypatch.setattr(summary_api, "slm_client_factory", lambda: client)
    case_id = make_case(runtime)
    first = http.post(url(case_id))
    assert client.started.wait(WAIT)  # the worker is inside the model call
    second = http.post(url(case_id))
    assert second.status_code == 202 and second.json() == first.json()
    assert http.get(url(case_id)).json()["status"] == "pending"
    gate.set()
    assert summary_api.wait_until_idle(WAIT)
    assert client.calls == 1
    assert http.get(url(case_id)).json()["status"] == "ready"


def test_failing_model_gives_failed_with_an_error(runtime, monkeypatch, http):
    client = FakeClient(error=SLMUnavailable("not running"))
    monkeypatch.setattr(summary_api, "slm_client_factory", lambda: client)
    case_id = make_case(runtime)
    assert http.post(url(case_id)).status_code == 202
    assert summary_api.wait_until_idle(WAIT)
    resp = http.get(url(case_id))
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == SHAPE
    assert body["status"] == "failed" and body["summary"] is None
    assert body["error"] == "model unavailable"


def test_guardrail_failure_is_reported_and_not_stored(runtime, monkeypatch, http):
    client = FakeClient("SUMMARY: Item 1 is a threat.\nMISSING INFORMATION:\n- None")
    monkeypatch.setattr(summary_api, "slm_client_factory", lambda: client)
    case_id = make_case(runtime)
    http.post(url(case_id))
    assert summary_api.wait_until_idle(WAIT)
    body = http.get(url(case_id)).json()
    assert body["status"] == "failed" and body["error"].startswith("guardrail: ")
    summary_api.reset_jobs()
    assert http.get(url(case_id)).status_code == 404  # nothing was stored


def test_a_crashing_job_is_failed_and_the_worker_keeps_going(runtime, monkeypatch, http):
    calls = {"n": 0}
    good = FakeClient()

    def factory():
        calls["n"] += 1
        if calls["n"] == 2:  # 1st call: POST builds the model info; 2nd: the job runs
            raise RuntimeError("cannot build client")
        return good

    monkeypatch.setattr(summary_api, "slm_client_factory", factory)
    case_id = make_case(runtime)
    http.post(url(case_id))
    assert summary_api.wait_until_idle(WAIT)
    body = http.get(url(case_id)).json()
    assert body["status"] == "failed" and body["error"] == "summary job failed"
    assert http.post(url(case_id)).status_code == 202  # a failed job can be requested again
    assert summary_api.wait_until_idle(WAIT)
    assert http.get(url(case_id)).json()["status"] == "ready"


def test_case_without_evidence_fails_without_calling_the_model(runtime, fake, http):
    case_id = make_case(runtime, with_evidence=False)
    http.post(url(case_id))
    assert summary_api.wait_until_idle(WAIT)
    body = http.get(url(case_id)).json()
    assert body["status"] == "failed" and body["error"] == "case has no evidence"
    assert fake.calls == 0


@pytest.mark.parametrize("method", ["post", "get"])
def test_unknown_case_is_404(runtime, fake, http, method):
    resp = getattr(http, method)(url(uuid.uuid4()))
    assert resp.status_code == 404 and resp.json() == {"detail": "Case not found."}
    assert fake.calls == 0


@pytest.mark.parametrize("method", ["post", "get"])
def test_bad_case_id_is_422(runtime, fake, http, method):
    resp = getattr(http, method)(url("not-a-uuid"))
    assert resp.status_code == 422


def test_get_before_any_post_is_404(runtime, fake, http):
    case_id = make_case(runtime)
    resp = http.get(url(case_id))
    assert resp.status_code == 404
    assert resp.json() == {"detail": "No summary has been requested for this case."}

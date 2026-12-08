"""Pipeline Inspector (app/inspector): off by default, token-protected, and its runs and tamper
test behave as described. Uses a development runtime in a temporary folder, the in-memory
Ethereum test chain and a fake SLM client, so no Docker, Ollama or real chain is needed."""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import inspector
from app.inspector import probes, runner
from app.runtime import reset_runtime
from app.services import blockchain_gateway
from app.services.merkle import merkle_root
from app.services.slm_client import SLMResult

TOKEN = "test-token"
SUMMARY = ("SUMMARY: Item 1 is a text file. No automated label is available.\n"
           "MISSING INFORMATION:\n- None")


class FakeSLM:
    model = "phi4-mini:3.8b-q4_K_M"

    def health(self):
        return {"reachable": True, "model": self.model, "model_available": True}

    def generate(self, prompt, *, system=None, max_tokens=256, stop=None):
        return SLMResult(SUMMARY, self.model, 50, 20, 0.1, 0.1, 0.2, 0.4, "stop")


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "FARDNAMA_KEK_FILE", "STORAGE_BACKEND", "IPFS_API_URL",
                 "ETH_RPC_URL", "REGISTRY_ADDRESS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("FARDNAMA_DEV_DATA_DIR", str(tmp_path / "dev"))
    monkeypatch.setenv("FARDNAMA_KEK_FILE", str(tmp_path / "missing_kek"))
    monkeypatch.setenv("FARDNAMA_UPLOAD_DIR", str(tmp_path / "evidence"))
    monkeypatch.setenv("INSPECTOR_SAMPLES_DIR", str(tmp_path / "samples"))
    monkeypatch.setenv(inspector.TOKEN_ENV, TOKEN)
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "chat.txt").write_text("kal milte hain\n", encoding="utf-8")
    import app.config

    app.config.get_settings.cache_clear()
    reset_runtime()
    monkeypatch.setattr("app.services.slm_client.get_slm_client", lambda: FakeSLM())
    app_ = FastAPI()
    assert inspector.mount_inspector(app_)
    yield TestClient(app_)
    reset_runtime()
    app.config.get_settings.cache_clear()


@pytest.fixture
def chain(monkeypatch):
    web3 = pytest.importorskip("web3")
    w3 = web3.Web3(web3.EthereumTesterProvider())
    gateway = blockchain_gateway.BlockchainGateway.deploy(w3)
    monkeypatch.setattr(blockchain_gateway, "cached_gateway", lambda: gateway)
    return gateway


def _wait(run_id, statuses=("done", "failed", "stopped", "paused"), timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = runner.get_run(run_id)
        if run.status in statuses:
            return run
        time.sleep(0.05)
    raise AssertionError(f"run stayed {runner.get_run(run_id).status}")


def _headers():
    return {"X-Inspector-Token": TOKEN}


def test_not_mounted_without_token(monkeypatch):
    monkeypatch.delenv(inspector.TOKEN_ENV, raising=False)
    app_ = FastAPI()
    assert inspector.mount_inspector(app_) is False
    assert TestClient(app_).get("/inspector").status_code == 404


def test_api_needs_the_token(client):
    assert client.get("/api/inspector/steps").status_code == 401
    assert client.get("/api/inspector/steps", headers={"X-Inspector-Token": "x"}).status_code == 401
    assert client.get("/api/inspector/steps", headers=_headers()).status_code == 200
    assert client.get(f"/api/inspector/steps?token={TOKEN}").status_code == 200
    assert client.get("/inspector").status_code == 200  # the page itself holds no data


def test_tree_levels_match_the_merkle_module():
    salt = bytes(range(32))
    for n in (1, 2, 3, 5, 8, 13):
        entries = [bytes([i]) * 32 for i in range(n)]
        levels = probes.tree_levels(salt, entries)
        assert levels[-1][0]["h"] == merkle_root(salt, entries).hex()
        assert len(levels[0]) == n


def test_full_run_with_chain_and_tamper_test(client, chain):
    response = client.post("/api/inspector/runs", headers=_headers(),
                           data={"sample": "chat.txt", "mode": "auto", "pace_ms": "0"})
    assert response.status_code == 201
    run = _wait(response.json()["id"], ("done", "failed"))
    assert run.status == "done", [e for e in run.events if e["kind"] == "run_failed"]
    assert run.step_status["ocr"] == "skipped"  # text files are stored and recorded only
    assert run.step_status["anchor"] == "done"
    assert run.step_status["summary"] == "done"
    views = [e for e in run.events if e["kind"] == "detail"]
    summary = next(e for e in views if e["view"] == "summary")
    assert summary["data"]["result"]["status"] == "ready"
    careful = next(e for e in views if e["step"] == "tamper" and e["title"].startswith("3."))
    checks = careful["data"]["checks"]
    assert checks[0]["ok"] is True       # the database alone is fooled
    assert checks[1]["ok"] is False      # the chain is not
    restored = next(e for e in views if e["title"].startswith("Rolled back"))
    assert restored["data"]["checks"][0]["ok"] is True


def test_step_mode_pauses_and_repeat_reuses_the_case(client, chain):
    meta = client.post("/api/inspector/runs", headers=_headers(),
                       data={"sample": "chat.txt", "include_summary": "false"}).json()
    run = _wait(meta["id"])
    assert run.status == "paused" and run.current == "receive"
    client.post(f"/api/inspector/runs/{run.id}/auto", headers=_headers())
    run = _wait(run.id, ("done", "failed"))
    assert run.status == "done"
    again = client.post(f"/api/inspector/runs/{run.id}/repeat?step=verify",
                        headers=_headers()).json()
    fork = _wait(again["id"])
    assert fork.status == "paused" and fork.current == "verify"
    assert fork.step_status["store"] == "reused"
    assert fork.ctx["case_id"] == run.ctx["case_id"]


def test_refused_upload_stops_the_run(client):
    options = runner.RunOptions(filename="evil.exe", data=b"MZ\x90\x00")
    run = _wait(runner.new_run(options, mode="auto").id, ("done", "failed"))
    assert run.status == "failed"
    assert run.step_status["receive"] == "failed"


def test_case_snapshot_endpoint(client, chain):
    meta = client.post("/api/inspector/runs", headers=_headers(),
                       data={"sample": "chat.txt", "mode": "auto", "pace_ms": "0",
                             "include_summary": "false", "include_tamper": "false"}).json()
    run = _wait(meta["id"], ("done", "failed"))
    snap = client.get(f"/api/inspector/cases/{run.ctx['case_id']}", headers=_headers()).json()
    assert snap["verify"]["ok"] is True
    assert snap["chain_check"]["ok"] is True
    assert [e["stage"] for e in snap["events"]] == ["INGEST", "COPY", "STORE"]
    assert client.get("/api/inspector/cases/not-a-uuid", headers=_headers()).status_code == 422


@pytest.mark.parametrize("filename, data, expected", [
    ("evil.zip", b"PK\x03\x04", "Extension .zip is NOT allowed"),
    ("empty.txt", b"", "is NOT valid"),
    ("fake.png", b"not an image", "Does NOT decode as an image"),
    ("wrong.pdf", b"plain text", "Content does NOT match the extension"),
])
def test_refused_checks_say_what_failed(client, filename, data, expected):
    options = runner.RunOptions(filename=filename, data=data)
    run = _wait(runner.new_run(options, mode="auto").id, ("done", "failed"))
    assert run.status == "failed"
    failed = [e["text"] for e in run.events if e["kind"] == "log" and e.get("tag") == "error"]
    assert any(expected in text for text in failed), failed

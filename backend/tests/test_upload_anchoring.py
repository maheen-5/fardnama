"""Blockchain anchoring in the upload endpoint: optional, and never able to fail the upload.

The success tests deploy the real EvidenceRegistry to an in-memory test chain (eth-tester); they
are skipped if web3 or eth-tester is not installed.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api import evidence as evidence_api
from app.database.orm import CaseRootRow, CustodyEventRow, EvidenceRow
from app.main import app
from app.runtime import Runtime, runtime_dependency
from app.services import blockchain_gateway as gateway_module
from app.services.blockchain_gateway import GatewayError, anchor_case
from app.services.evidence_pipeline import EvidencePipeline
from app.services.storage import LocalStorage
from conftest import sign_in

client = TestClient(app)


@pytest.fixture(autouse=True)
def runtime(factory, kek, tmp_path, use_tiny_model):
    backend = LocalStorage(tmp_path)
    test_runtime = Runtime(session_factory=factory, kek=kek, backend=backend, mode="test")
    app.dependency_overrides[runtime_dependency] = lambda: test_runtime
    gateway_module.reset_cached_gateway()
    yield test_runtime
    gateway_module.reset_cached_gateway()
    app.dependency_overrides.pop(runtime_dependency, None)


@pytest.fixture(autouse=True)
def signed_in(runtime):
    """Every request in this file is made by a signed-in victim."""
    headers, user = sign_in(client)
    client.headers.update(headers)
    yield user
    client.headers.pop("Authorization", None)


@pytest.fixture()
def chain_gateway():
    pytest.importorskip("web3")
    pytest.importorskip("eth_tester")
    from web3 import EthereumTesterProvider, Web3

    return gateway_module.BlockchainGateway.deploy(Web3(EthereumTesterProvider()))


class FailingGateway:
    """Nothing is on the chain yet, and submitting a root fails."""

    def index_of(self, commitment, root):
        return None

    def submit_root(self, commitment, root, event_count):
        raise GatewayError("anchoring failed: connection refused")


def _upload_text():
    response = client.post(
        "/api/evidence/upload",
        data={"consent": "true"},
        files={"file": ("note.txt", b"sample text", "text/plain")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _events(runtime, case_id):
    with runtime.session_factory() as session:
        return session.execute(
            select(func.count()).select_from(CustodyEventRow)
            .where(CustodyEventRow.case_id == case_id)
        ).scalar_one()


def _root_rows(runtime, case_id):
    with runtime.session_factory() as session:
        return session.execute(
            select(CaseRootRow).where(CaseRootRow.case_id == case_id).order_by(CaseRootRow.idx)
        ).scalars().all()


def test_anchoring_is_disabled_without_the_env_vars(runtime, monkeypatch):
    monkeypatch.delenv("ETH_RPC_URL", raising=False)
    monkeypatch.delenv("REGISTRY_ADDRESS", raising=False)
    body = _upload_text()
    assert body["anchor"] == {"status": "disabled"}
    assert gateway_module.cached_gateway() is None
    # Every existing field is still there.
    for name in ("case_id", "evidence_id", "sha256", "ledger", "severity", "message"):
        assert name in body
    assert body["ledger"]["verified"] is True


def test_one_env_var_alone_still_means_disabled(monkeypatch):
    monkeypatch.setenv("ETH_RPC_URL", "http://127.0.0.1:8545")
    monkeypatch.delenv("REGISTRY_ADDRESS", raising=False)
    assert _upload_text()["anchor"] == {"status": "disabled"}


def test_the_gateway_is_built_once_per_process(monkeypatch):
    built = []
    monkeypatch.setenv("ETH_RPC_URL", "http://127.0.0.1:8545")
    monkeypatch.setenv("REGISTRY_ADDRESS", "0x" + "11" * 20)
    monkeypatch.setattr(gateway_module.BlockchainGateway, "from_env",
                        classmethod(lambda cls: built.append(1) or FailingGateway()))
    first = gateway_module.cached_gateway()
    assert gateway_module.cached_gateway() is first
    assert built == [1]
    gateway_module.reset_cached_gateway()
    gateway_module.cached_gateway()
    assert built == [1, 1]


def test_upload_anchors_the_root(runtime, chain_gateway, monkeypatch):
    monkeypatch.setattr(evidence_api, "cached_gateway", lambda: chain_gateway)
    body = _upload_text()

    anchor = body["anchor"]
    assert anchor["status"] == "anchored"
    assert anchor["tx_hash"].startswith("0x")
    assert isinstance(anchor["block_number"], int)

    rows = _root_rows(runtime, body["case_id"])
    assert rows[-1].tx_hash == anchor["tx_hash"]
    assert rows[-1].block_number == anchor["block_number"]
    with runtime.session_factory() as session:
        commitment = bytes(
            EvidencePipeline(session, runtime.kek, runtime.backend)
            .ledger.commitment_for(body["case_id"])
        )
    assert chain_gateway.verify(commitment, bytes.fromhex(body["ledger"]["root"]))


def test_a_gateway_error_leaves_the_upload_saved_and_pending(runtime, monkeypatch, caplog):
    monkeypatch.setattr(evidence_api, "cached_gateway", lambda: FailingGateway())
    with caplog.at_level("INFO", logger=evidence_api.logger.name):
        body = _upload_text()

    assert body["anchor"] == {"status": "pending"}
    assert body["ledger"]["verified"] is True
    assert _events(runtime, body["case_id"]) == 5  # INGEST, COPY, STORE, OCR, CLASSIFY
    with runtime.session_factory() as session:
        assert session.get(EvidenceRow, body["evidence_id"]) is not None
    assert all(row.tx_hash is None for row in _root_rows(runtime, body["case_id"]))

    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert errors and "connection refused" in errors[0].getMessage()
    assert all(body["case_id"] not in r.getMessage() for r in caplog.records)


def test_a_failure_after_writing_rolls_back_only_the_anchoring(
    runtime, chain_gateway, monkeypatch
):
    """anchor_case stores the tx hash, then something fails: the savepoint drops just that."""
    def anchor_then_fail(ledger, gateway, case_id):
        anchor_case(ledger, gateway, case_id)
        raise RuntimeError("unexpected failure after recording the anchor")

    monkeypatch.setattr(evidence_api, "cached_gateway", lambda: chain_gateway)
    monkeypatch.setattr(evidence_api, "anchor_case", anchor_then_fail)
    body = _upload_text()

    assert body["anchor"] == {"status": "pending"}
    assert _events(runtime, body["case_id"]) == 5
    rows = _root_rows(runtime, body["case_id"])
    assert rows and all(row.tx_hash is None for row in rows)


def test_a_pending_root_is_anchored_by_a_later_call(runtime, chain_gateway, monkeypatch):
    monkeypatch.setattr(evidence_api, "cached_gateway", lambda: FailingGateway())
    body = _upload_text()
    assert body["anchor"]["status"] == "pending"

    with runtime.session_factory.begin() as session:
        pipeline = EvidencePipeline(session, runtime.kek, runtime.backend)
        outcomes = anchor_case(pipeline.ledger, chain_gateway, body["case_id"])
    assert [o.status for o in outcomes] == ["anchored"]
    assert _root_rows(runtime, body["case_id"])[-1].tx_hash == outcomes[-1].tx_hash

"""Blockchain Gateway (Section 3): the web3 client, anchoring a case, and the tamper check.

The tests deploy the real EvidenceRegistry bytecode to an in-memory test chain (eth-tester), so no
Docker or Hardhat node is needed. They are skipped if web3 is not installed.
"""
import pytest
from sqlalchemy import text

web3 = pytest.importorskip("web3")
pytest.importorskip("eth_tester")

from web3 import EthereumTesterProvider, Web3  # noqa: E402

from app.services.blockchain_gateway import (  # noqa: E402
    ARTIFACT_PATH,
    BlockchainGateway,
    GatewayError,
    anchor_case,
    check_case_anchors,
    load_artifact,
)
from app.services.disclosure import verify_disclosure  # noqa: E402

RAW = b"\x89PNG synthetic screenshot bytes " * 20
C1, C2 = bytes([1]) * 32, bytes([2]) * 32
R1, R2, R3 = bytes([11]) * 32, bytes([12]) * 32, bytes([13]) * 32


@pytest.fixture()
def w3():
    return Web3(EthereumTesterProvider())


@pytest.fixture()
def gateway(w3):
    return BlockchainGateway.deploy(w3)


# ---- Artifact and construction -------------------------------------------------------------

def test_the_exported_artifact_has_an_abi_and_bytecode():
    artifact = load_artifact()
    names = {item.get("name") for item in artifact["abi"]}
    assert {"anchorRoot", "isAnchored", "getAnchor", "latestAnchor"} <= names
    assert artifact["bytecode"].startswith("0x") and len(artifact["bytecode"]) > 100


def test_a_missing_artifact_gives_a_clear_error(tmp_path):
    with pytest.raises(GatewayError, match="export-artifact"):
        load_artifact(tmp_path / "missing.json")
    assert ARTIFACT_PATH.exists()


def test_from_env_needs_a_url_and_an_address():
    with pytest.raises(GatewayError, match="ETH_RPC_URL"):
        BlockchainGateway.from_env({})
    with pytest.raises(GatewayError, match="REGISTRY_ADDRESS"):
        BlockchainGateway.from_env({"ETH_RPC_URL": "http://127.0.0.1:8545"})


def test_a_bad_address_or_key_is_refused(w3):
    with pytest.raises(GatewayError, match="address"):
        BlockchainGateway(w3, "not-an-address")
    with pytest.raises(GatewayError, match="private key"):
        BlockchainGateway(w3, "0x" + "11" * 20, private_key="nonsense")


def test_the_gateway_reports_that_it_is_connected(gateway):
    assert gateway.is_connected() is True


# ---- Submitting and reading roots ----------------------------------------------------------

def test_submit_root_returns_the_index_transaction_and_block(gateway):
    receipt = gateway.submit_root(C1, R1, 6)
    assert receipt.index == 0 and receipt.event_count == 6 and receipt.root == R1
    assert receipt.tx_hash.startswith("0x") and len(receipt.tx_hash) == 66
    assert receipt.block_number >= 1


def test_a_submitted_root_can_be_read_back(gateway):
    receipt = gateway.submit_root(C1, R1, 6)
    stored = gateway.get_anchor(C1, 0)
    assert stored.root == R1 and stored.event_count == 6
    assert stored.block_number == receipt.block_number and stored.timestamp > 0
    assert gateway.anchor_count(C1) == 1
    assert gateway.latest_anchor(C1) == stored


def test_the_history_grows_and_indexes_follow(gateway):
    assert gateway.submit_root(C1, R1, 3).index == 0
    assert gateway.submit_root(C1, R2, 6).index == 1
    assert gateway.latest_anchor(C1).root == R2
    assert gateway.index_of(C1, R1) == 0 and gateway.index_of(C1, R2) == 1
    assert gateway.index_of(C1, R3) is None


def test_nothing_anchored_means_no_latest_anchor(gateway):
    assert gateway.latest_anchor(C1) is None and gateway.anchor_count(C1) == 0


def test_verify_is_true_only_for_the_anchored_root_and_commitment(gateway):
    gateway.submit_root(C1, R1, 3)
    assert gateway.verify(C1, R1) is True
    assert gateway.verify(C1, R2) is False  # a different root
    assert gateway.verify(C2, R1) is False  # a different case


def test_the_registry_refuses_a_repeated_root(gateway):
    gateway.submit_root(C1, R1, 3)
    with pytest.raises(GatewayError, match="RootAlreadyAnchored"):
        gateway.submit_root(C1, R1, 9)


def test_the_registry_refuses_an_event_count_that_does_not_increase(gateway):
    gateway.submit_root(C1, R1, 6)
    with pytest.raises(GatewayError, match="EventCountMustIncrease"):
        gateway.submit_root(C1, R2, 6)


def test_the_registry_refuses_an_unauthorised_account(w3, gateway):
    stranger = BlockchainGateway(w3, gateway.address)
    stranger._sender = w3.eth.accounts[1]  # not an anchorer
    with pytest.raises(GatewayError, match="NotAnchorer"):
        stranger.submit_root(C1, R1, 3)


def test_bad_inputs_are_refused_before_any_transaction(gateway):
    with pytest.raises(ValueError):
        gateway.submit_root(b"short", R1, 3)
    with pytest.raises(ValueError):
        gateway.submit_root(C1, b"short", 3)
    with pytest.raises(ValueError):
        gateway.submit_root(C1, R1, 0)
    assert gateway.anchor_count(C1) == 0


def test_a_transaction_can_be_signed_with_a_private_key(w3, gateway):
    account = w3.eth.account.create()
    funded = w3.eth.accounts[0]
    w3.eth.wait_for_transaction_receipt(
        w3.eth.send_transaction({"from": funded, "to": account.address, "value": 10**18})
    )
    w3.eth.contract(address=gateway.address, abi=load_artifact()["abi"]).functions.setAnchorer(
        account.address, True).transact({"from": funded})
    signing = BlockchainGateway(w3, gateway.address, private_key=account.key.hex())
    receipt = signing.submit_root(C1, R1, 3)
    assert signing.sender == account.address
    assert gateway.is_anchored(C1, R1) and receipt.index == 0


def test_find_transaction_recovers_the_hash_from_the_event(gateway):
    receipt = gateway.submit_root(C1, R1, 3)
    assert gateway.find_transaction(C1, 0) == (receipt.tx_hash, receipt.block_number)
    assert gateway.find_transaction(C1, 5) is None


# ---- Anchoring a case ----------------------------------------------------------------------

@pytest.fixture()
def case(pipeline):
    return pipeline.create_case()


def filled(pipeline, case_id, raw=RAW):
    return pipeline.ingest(case_id, raw, "png")


def test_anchor_case_anchors_the_recorded_root_and_stores_the_transaction(
    pipeline, case, gateway
):
    filled(pipeline, case.case_id)
    outcomes = anchor_case(pipeline.ledger, gateway, case.case_id)
    assert [o.status for o in outcomes] == ["anchored"]
    entry = pipeline.ledger.root_history(case.case_id).entries[0]
    assert entry.tx_hash == outcomes[0].tx_hash and entry.block_number == outcomes[0].block_number
    assert gateway.verify(case.case_commitment, entry.root)


def test_only_the_commitment_and_the_root_go_on_the_chain(pipeline, case, gateway, w3):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    block = w3.eth.get_block("latest", full_transactions=True)
    tx = block["transactions"][0]
    data = bytes(tx.get("input", tx.get("data", b"")))
    assert len(data) == 4 + 32 * 3  # selector + commitment + root + event count, nothing else
    assert case.case_id.replace("-", "").encode() not in data
    assert bytes.fromhex(case.case_id.replace("-", "")) not in data
    assert case.case_salt not in data


def test_calling_anchor_case_twice_sends_no_second_transaction(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    again = anchor_case(pipeline.ledger, gateway, case.case_id)
    assert [o.status for o in again] == ["already_recorded"]
    assert gateway.anchor_count(case.case_commitment) == 1


def test_new_evidence_gets_a_new_root_and_a_new_anchor(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    filled(pipeline, case.case_id, RAW + b"2")
    outcomes = anchor_case(pipeline.ledger, gateway, case.case_id)
    assert [o.status for o in outcomes] == ["already_recorded", "anchored"]
    assert gateway.anchor_count(case.case_commitment) == 2
    assert gateway.latest_anchor(case.case_commitment).event_count == 6


def test_a_root_that_reached_the_chain_but_was_not_recorded_is_recovered(
    pipeline, case, gateway
):
    filled(pipeline, case.case_id)
    entry = pipeline.ledger.record_root(case.case_id)
    sent = gateway.submit_root(case.case_commitment, entry.root, entry.event_count)
    # the database never learned of the transaction (a crash after sending)
    outcomes = anchor_case(pipeline.ledger, gateway, case.case_id)
    assert [o.status for o in outcomes] == ["recovered"]
    assert outcomes[0].tx_hash == sent.tx_hash
    assert gateway.anchor_count(case.case_commitment) == 1  # no second transaction


def test_a_later_root_cannot_be_anchored_before_an_earlier_one(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    pipeline.ledger.record_root(case.case_id)
    filled(pipeline, case.case_id, RAW + b"2")
    second = pipeline.ledger.record_root(case.case_id)
    gateway.submit_root(case.case_commitment, second.root, second.event_count)  # skips the first
    with pytest.raises(GatewayError, match="EventCountMustIncrease"):
        anchor_case(pipeline.ledger, gateway, case.case_id)  # the chain refuses the older root


def test_a_root_on_the_chain_that_the_case_does_not_know_is_reported(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    gateway.submit_root(case.case_commitment, bytes([99]) * 32, 1)  # unknown to the database
    with pytest.raises(GatewayError, match="does not know"):
        anchor_case(pipeline.ledger, gateway, case.case_id)


def test_the_disclosure_verifier_can_use_the_gateway_as_its_anchor_check(
    pipeline, case, gateway
):
    ing = filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    package = pipeline.disclose(case.case_id, ing.evidence_id)
    result = verify_disclosure(package, anchor_check=gateway.verify)
    assert result.ok and result.anchored is True


def test_the_disclosure_verifier_fails_when_the_root_was_never_anchored(
    pipeline, case, gateway
):
    ing = filled(pipeline, case.case_id)
    pipeline.finish(case.case_id)  # recorded, not anchored
    package = pipeline.disclose(case.case_id, ing.evidence_id)
    result = verify_disclosure(package, anchor_check=gateway.verify)
    assert result.anchored is False and not result.ok


# ---- Checking a case against the chain -----------------------------------------------------

def test_an_untouched_anchored_case_checks_out(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert report.ok and report.checked == 1 and report.pending == [] and report.problems == []


def test_a_recorded_but_unanchored_root_is_pending_not_a_failure(pipeline, case, gateway):
    filled(pipeline, case.case_id)
    pipeline.finish(case.case_id)
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert report.ok and report.pending == [0] and report.checked == 0


def test_a_changed_custody_event_is_caught_after_anchoring(pipeline, case, gateway, session):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    session.execute(text(
        "UPDATE custody_events SET output_hash = :h WHERE case_id = :c AND case_seq = 1"
    ), {"h": "ab" * 32, "c": case.case_id})
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert not report.ok
    assert any("altered" in p or "do not match" in p for p in report.problems)


def test_a_deleted_event_is_caught_after_anchoring(pipeline, case, gateway, session):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    session.execute(text(
        "DELETE FROM custody_events WHERE case_id = :c AND case_seq = 3"
    ), {"c": case.case_id})
    assert not check_case_anchors(pipeline.ledger, gateway, case.case_id).ok


def test_a_rewritten_local_root_no_longer_matches_the_chain(pipeline, case, gateway, session):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    session.execute(text(
        "UPDATE case_roots SET root = :r WHERE case_id = :c AND idx = 0"
    ), {"r": "cd" * 32, "c": case.case_id})
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert not report.ok


def test_a_local_history_row_deleted_while_the_chain_remembers_it_is_caught(
    pipeline, case, gateway, session
):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    session.execute(text("DELETE FROM case_roots WHERE case_id = :c"), {"c": case.case_id})
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert not report.ok
    assert any("more anchored roots" in p for p in report.problems)


def test_a_wrong_block_number_in_the_database_is_caught(pipeline, case, gateway, session):
    filled(pipeline, case.case_id)
    anchor_case(pipeline.ledger, gateway, case.case_id)
    session.execute(text(
        "UPDATE case_roots SET block_number = 9999 WHERE case_id = :c"), {"c": case.case_id})
    report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
    assert not report.ok and any("different block" in p for p in report.problems)

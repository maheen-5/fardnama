"""FardNama - blockchain anchoring demo (synthetic data, in-memory test chain).

Shows: anchor a case's Merkle root, verify it, and catch tampering (altered file or record).
Run from the backend folder:   python demo\\demo_anchoring.py
With --rpc it uses ETH_RPC_URL and REGISTRY_ADDRESS (an already-deployed registry) instead.
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402
from web3 import EthereumTesterProvider, Web3  # noqa: E402

from app.database.connection import init_db, make_engine, make_session_factory  # noqa: E402
from app.services.blockchain_gateway import (  # noqa: E402
    BlockchainGateway,
    anchor_case,
    check_case_anchors,
)
from app.services.case_crypto import MasterKey  # noqa: E402
from app.services.disclosure import verify_disclosure  # noqa: E402
from app.services.evidence_pipeline import EvidencePipeline  # noqa: E402
from app.services.storage import LocalStorage  # noqa: E402

LINE = "=" * 70
failures = []


def check(label, condition):
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}")
    if not condition:
        failures.append(label)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="FardNama blockchain anchoring demo")
    parser.add_argument(
        "--rpc", action="store_true",
        help="use the node at ETH_RPC_URL and the already-deployed registry at "
             "REGISTRY_ADDRESS instead of a fresh in-memory test chain",
    )
    return parser.parse_args(argv)


def show_anchors(outcomes):
    for o in outcomes:
        print(f"  anchor #{o.index}: status={o.status}  tx={o.tx_hash}  block={o.block_number}")


def main(argv=None):
    args = parse_args(argv)
    print(LINE)
    print("FARDNAMA - BLOCKCHAIN ANCHORING DEMO (synthetic data)")
    print(LINE)

    engine = make_engine("sqlite://")
    init_db(engine)
    if args.rpc:
        gateway = BlockchainGateway.from_env()
        print(f"\n  chain    : RPC node (ETH_RPC_URL)\n  registry : {gateway.address}")
    else:
        gateway = BlockchainGateway.deploy(Web3(EthereumTesterProvider()))
        print(f"\n  chain    : in-memory test chain\n  registry : {gateway.address}")

    with tempfile.TemporaryDirectory() as folder, make_session_factory(engine)() as session:
        pipeline = EvidencePipeline(session, MasterKey.generate(), LocalStorage(Path(folder)))
        case = pipeline.create_case()
        first = pipeline.ingest(case.case_id, b"\x89PNG first synthetic screenshot " * 20, "png")
        pipeline.ingest(case.case_id, b"\x89PNG second synthetic screenshot " * 20, "png")

        print("\n[1] Anchor the case's Merkle root on the chain")
        outcome = anchor_case(pipeline.ledger, gateway, case.case_id)[0]
        print(f"  root         : {outcome.root.hex()}")
        print(f"  transaction  : {outcome.tx_hash}")
        print(f"  block number : {outcome.block_number}")
        check("the root was anchored", outcome.status == "anchored")
        check("the chain returns the same root",
              gateway.latest_anchor(case.case_commitment).root == outcome.root)
        check("anchoring again sends no second transaction",
              anchor_case(pipeline.ledger, gateway, case.case_id)[0].status == "already_recorded"
              and gateway.anchor_count(case.case_commitment) == 1)

        print("\n[2] Verify against the chain")
        report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
        check("recomputed roots equal the anchored roots", report.ok and report.checked == 1)
        package = pipeline.disclose(case.case_id, first.evidence_id)
        result = verify_disclosure(package, anchor_check=gateway.verify)
        check("a disclosure package is confirmed by the chain", result.ok and result.anchored)

        print("\n[3] New evidence gets a new root, the old anchor stays")
        pipeline.ingest(case.case_id, b"\x89PNG third synthetic screenshot " * 20, "png")
        outcomes = anchor_case(pipeline.ledger, gateway, case.case_id)
        if args.rpc:
            show_anchors(outcomes)
        statuses = [o.status for o in outcomes]
        check("a second root was anchored", statuses == ["already_recorded", "anchored"])
        check("the chain holds both roots", gateway.anchor_count(case.case_commitment) == 2)

        print("\n[4] Tampering is caught")
        check("the registry refuses to anchor the same root again", _refused(
            lambda: gateway.submit_root(case.case_commitment, outcome.root, 99)))
        session.execute(text(
            "UPDATE custody_events SET output_hash = :h WHERE case_id = :c AND case_seq = 1"
        ), {"h": "ab" * 32, "c": case.case_id})
        report = check_case_anchors(pipeline.ledger, gateway, case.case_id)
        check("an altered custody record no longer matches the anchored root", not report.ok)

    print("\n" + LINE)
    print("RESULT: ALL CHECKS PASSED" if not failures else f"RESULT: {len(failures)} FAILED")
    print(LINE)
    return 1 if failures else 0


def _refused(action):
    try:
        action()
    except Exception:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())

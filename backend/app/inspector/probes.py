"""Read-only looks at the running system for the Pipeline Inspector.

``service_status``  is each part of the stack up, and what is it (database, IPFS, chain, model,
                    classifier, OCR)?
``case_snapshot``   everything the ledger knows about one case: custody events, Merkle tree levels,
                    root history with anchors, and a fresh verification against the chain. Works
                    for any case, including ones uploaded from the Flutter app.

Nothing here writes to the database, IPFS or the chain. Several helpers reach into private
attributes (``_client``, ``_w3``) of the storage and gateway objects; that is acceptable for a
demonstration tool and keeps the production classes unchanged.
"""
from __future__ import annotations

import os
from typing import Any, Optional, Sequence

from sqlalchemy import func, select

from app.database.orm import CaseRootRow, CaseRow, CustodyEventRow, EvidenceRow
from app.services.merkle import leaf_hash, merkle_proof, merkle_root, node_hash


def short(value: Optional[str], n: int = 10) -> Optional[str]:
    if not value:
        return value
    return value if len(value) <= 2 * n + 1 else f"{value[:n]}…{value[-4:]}"


# ---- Merkle tree ----------------------------------------------------------------------------

def tree_levels(case_salt: bytes, entry_hashes: Sequence[bytes]) -> list:
    """Every level of the case tree as hex, leaves first, built with the same rules as
    app.services.merkle (0x00 leaf prefix, 0x01 node prefix, unpaired last node promoted).

    Each node is ``{"h": hex, "promoted": bool}``.
    """
    level = [{"h": leaf_hash(case_salt, e).hex(), "promoted": False} for e in entry_hashes]
    levels = [level]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level) - 1, 2):
            nxt.append({"h": node_hash(bytes.fromhex(level[i]["h"]),
                                       bytes.fromhex(level[i + 1]["h"])).hex(),
                        "promoted": False})
        if len(level) % 2 == 1:
            nxt.append({"h": level[-1]["h"], "promoted": True})
        levels.append(nxt)
        level = nxt
    if entry_hashes and levels[-1][0]["h"] != merkle_root(case_salt, entry_hashes).hex():
        raise RuntimeError("inspector tree differs from app.services.merkle")  # never expected
    return levels


def proof_json(case_salt: bytes, entry_hashes: Sequence[bytes], index: int) -> list:
    return [{"sibling": s.hex(), "side": side}
            for s, side in merkle_proof(case_salt, entry_hashes, index)]


# ---- services -------------------------------------------------------------------------------

def _ipfs_rpc(backend: Any, path: str, **params: Any) -> Any:
    client = getattr(backend, "_client", None)
    if client is None:
        raise RuntimeError("not an IPFS backend")
    response = client.post(path, params=params or None, timeout=5)
    response.raise_for_status()
    return response.json()


def ipfs_details(backend: Any) -> dict:
    """Version, peers, routing and repo size of the private node (IPFS backends only)."""
    if not hasattr(backend, "_client"):
        return {"ok": True, "kind": "local files", "detail": type(backend).__name__}
    out: dict = {"kind": "private IPFS (Kubo)"}
    try:
        out["version"] = _ipfs_rpc(backend, "/api/v0/version").get("Version")
        node = _ipfs_rpc(backend, "/api/v0/id")
        out["peer_id"] = node.get("ID")
        peers = _ipfs_rpc(backend, "/api/v0/swarm/peers").get("Peers") or []
        out["peers"] = len(peers)
        out["bootstrap"] = len(_ipfs_rpc(backend, "/api/v0/bootstrap/list").get("Peers") or [])
        out["routing"] = _ipfs_rpc(backend, "/api/v0/config", arg="Routing.Type").get("Value")
        stat = _ipfs_rpc(backend, "/api/v0/repo/stat")
        out["repo_objects"] = stat.get("NumObjects")
        out["repo_bytes"] = stat.get("RepoSize")
        out["ok"] = True
    except Exception as exc:  # report, never raise
        out.update(ok=False, error=type(exc).__name__)
    return out


def chain_details() -> dict:
    try:
        from app.services.blockchain_gateway import cached_gateway

        gateway = cached_gateway()
    except Exception as exc:
        return {"ok": False, "status": "error", "error": str(exc)[:200]}
    if gateway is None:
        return {"ok": False, "status": "disabled",
                "detail": "ETH_RPC_URL or REGISTRY_ADDRESS is not set"}
    w3 = gateway._w3
    try:
        code = w3.eth.get_code(gateway.address)
        return {
            "ok": len(code) > 0, "status": "connected",
            "rpc": os.getenv("ETH_RPC_URL"), "chain_id": int(w3.eth.chain_id),
            "block": int(w3.eth.block_number), "registry": gateway.address,
            "registry_code_bytes": len(code), "sender": gateway.sender,
        }
    except Exception as exc:
        return {"ok": False, "status": "unreachable", "error": type(exc).__name__}


def model_details() -> dict:
    try:
        from app.services.slm_client import get_slm_client

        client = get_slm_client()
        health = client.health()
        health.update(url=client.base_url, threads=client.threads,
                      ok=bool(health.get("reachable") and health.get("model_available")))
        return health
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


def classifier_details() -> dict:
    try:
        from app.services.classifier_model import get_classifier

        clf = get_classifier()
        meta = clf.meta
        return {"ok": True, "name": meta.get("name"), "version": meta.get("version"),
                "dataset_version": meta.get("dataset_version"), "labels": list(clf.labels),
                "file_sha256": short(clf.file_sha256)}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__,
                "detail": "set FARDNAMA_CLASSIFIER_MODEL to the .joblib file"}


def ocr_details() -> dict:
    from app.services.ocr import ocr_status

    status = ocr_status()
    status["ok"] = bool(status.get("available"))
    return status


def database_details(runtime: Any) -> dict:
    try:
        with runtime.session_factory() as session:
            dialect = session.get_bind().dialect.name
            cases = session.execute(select(func.count()).select_from(CaseRow)).scalar()
            events = session.execute(select(func.count()).select_from(CustodyEventRow)).scalar()
        return {"ok": True, "dialect": dialect, "mode": runtime.mode, "cases": cases,
                "custody_events": events}
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__}


def service_status() -> dict:
    from app.runtime import RuntimeNotConfigured, get_runtime

    try:
        runtime = get_runtime()
    except RuntimeNotConfigured as exc:
        return {"runtime": {"ok": False, "error": str(exc)}}
    return {
        "database": database_details(runtime),
        "storage": ipfs_details(runtime.backend),
        "chain": chain_details(),
        "model": model_details(),
        "classifier": classifier_details(),
        "ocr": ocr_details(),
    }


# ---- one case -------------------------------------------------------------------------------

def recent_cases(runtime: Any, limit: int = 20) -> list:
    with runtime.session_factory() as session:
        rows = session.execute(
            select(CaseRow).order_by(CaseRow.created_at.desc()).limit(limit)).scalars().all()
        out = []
        for row in rows:
            items = session.execute(select(func.count()).select_from(EvidenceRow)
                                    .where(EvidenceRow.case_id == row.case_id)).scalar()
            events = session.execute(select(func.count()).select_from(CustodyEventRow)
                                     .where(CustodyEventRow.case_id == row.case_id)).scalar()
            out.append({"case_id": row.case_id, "created_at": str(row.created_at),
                        "items": items, "events": events})
        return out


def case_snapshot(session: Any, ledger: Any, case_id: str, gateway: Any = None,
                  focus_subject: Optional[str] = None) -> dict:
    """Custody events, tree, roots and checks of one case (read-only)."""
    case = session.get(CaseRow, case_id)
    salt = bytes(case.case_salt)
    events = ledger.events_for_case(case_id)
    entries = [bytes.fromhex(e.entry_hash) for e in sorted(events, key=lambda e: e.case_seq)]
    items = session.execute(
        select(EvidenceRow).where(EvidenceRow.case_id == case_id)
        .order_by(EvidenceRow.created_at, EvidenceRow.evidence_id)).scalars().all()
    numbers = {row.evidence_id: n for n, row in enumerate(items, start=1)}
    roots = session.execute(select(CaseRootRow).where(CaseRootRow.case_id == case_id)
                            .order_by(CaseRootRow.idx)).scalars().all()
    snapshot = {
        "case_id": case_id,
        "commitment": bytes(case.case_commitment).hex(),
        "salt_preview": salt.hex()[:8] + "…",
        "items": [{"n": numbers[r.evidence_id], "evidence_id": r.evidence_id,
                   "extension": r.extension, "size_bytes": r.size_bytes,
                   "sha256": r.sha256_original, "cid_original": r.cid_original,
                   "cid_copy": r.cid_copy} for r in items],
        "events": [{
            "case_seq": e.case_seq, "stage": e.stage,
            "subject": ("case" if e.evidence_id == case_id
                        else f"Item {numbers.get(e.evidence_id, '?')}"),
            "subject_id": e.evidence_id, "output_hash": e.output_hash,
            "prev_entry_hash": e.prev_entry_hash, "entry_hash": e.entry_hash,
            "timestamp_ms": e.timestamp_ms,
            "focus": focus_subject is not None and e.evidence_id == focus_subject,
        } for e in sorted(events, key=lambda e: e.case_seq)],
        "levels": tree_levels(salt, entries) if entries else [],
        "roots": [{"index": r.idx, "root": r.root, "event_count": r.event_count,
                   "created_ms": r.created_ms, "tx_hash": r.tx_hash,
                   "block_number": r.block_number} for r in roots],
    }
    check = ledger.verify_case(case_id)
    snapshot["verify"] = {"ok": check.ok, "problems": check.problems}
    if gateway is not None:
        from app.services.blockchain_gateway import check_case_anchors

        try:
            report = check_case_anchors(ledger, gateway, case_id)
            snapshot["chain_check"] = {"ok": report.ok, "problems": report.problems,
                                       "pending": report.pending, "checked": report.checked}
        except Exception as exc:
            snapshot["chain_check"] = {"ok": False, "problems": [f"chain unreachable: {exc}"[:200]]}
    return snapshot

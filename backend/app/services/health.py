"""What is up and what is not: the public /health summary and the operator health board.

``public_health``  for /health (no login): booleans and short status words only. It tells a load
                   balancer or a person preparing the demo what works, never paths, addresses,
                   keys or counts.
``admin_health``   for /api/admin/health (admin login): one tile per part of the stack with a
                   little more detail (versions, chain id, registry address, model name). Still
                   no file paths, secrets or evidence.

Nothing here raises: every probe reports a failure as data.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from sqlalchemy import text

logger = logging.getLogger(__name__)


def _runtime() -> tuple[Optional[Any], Optional[str]]:
    from app.runtime import RuntimeNotConfigured, get_runtime

    try:
        return get_runtime(), None
    except RuntimeNotConfigured:
        return None, "not_configured"
    except Exception as exc:  # database unreachable at start-up, IPFS down, ...
        logger.error("Runtime unavailable: %s", type(exc).__name__)
        return None, "error"


def _database(runtime: Any) -> dict:
    try:
        with runtime.session_factory() as session:
            session.execute(text("SELECT 1"))
            dialect = session.get_bind().dialect.name
        return {"ok": True, "detail": dialect, "mode": runtime.mode}
    except Exception as exc:
        return {"ok": False, "detail": type(exc).__name__}


def _storage(runtime: Any) -> dict:
    backend = runtime.backend
    health = getattr(backend, "health", None)
    if health is None:
        return {"ok": True, "kind": "local", "detail": "encrypted local files (development)"}
    try:
        return {"ok": True, "kind": "ipfs", "detail": f"private IPFS node, Kubo {health()}"}
    except Exception as exc:
        return {"ok": False, "kind": "ipfs", "detail": type(exc).__name__}


def _chain() -> dict:
    from app.services.blockchain_gateway import anchoring_configured, cached_gateway

    if not anchoring_configured():
        return {"ok": False, "status": "disabled",
                "detail": "Anchoring disabled (ETH_RPC_URL or REGISTRY_ADDRESS not set)"}
    try:
        gateway = cached_gateway()
        w3 = gateway._w3  # read-only calls only
        code = w3.eth.get_code(gateway.address)
        if not code:
            return {"ok": False, "status": "no_contract", "registry": gateway.address,
                    "detail": "No contract at REGISTRY_ADDRESS (redeploy the registry)"}
        return {"ok": True, "status": "connected", "chain_id": int(w3.eth.chain_id),
                "block": int(w3.eth.block_number), "registry": gateway.address}
    except Exception as exc:
        return {"ok": False, "status": "unreachable", "detail": type(exc).__name__}


def _ocr() -> dict:
    from app.services.ocr import ocr_status

    status = ocr_status()
    if status.get("available"):
        return {"ok": True, "detail": f"Tesseract {status.get('tesseract_version')}"}
    return {"ok": False, "detail": "Tesseract not found"}


def _classifier(load: bool) -> dict:
    from app.services import classifier_model

    try:
        clf = classifier_model.get_classifier() if load else classifier_model.loaded_classifier()
    except Exception:
        clf = None
    if clf is None:
        return {"ok": False, "detail": "Classifier model not loaded (file missing or refused)"}
    meta = clf.meta
    return {"ok": True, "name": meta.get("name"), "version": meta.get("version"),
            "dataset_version": meta.get("dataset_version"),
            "sha256_prefix": clf.file_sha256[:12],
            "hash_pinned": classifier_model.expected_sha256() is not None}


def _slm() -> dict:
    try:
        from app.services.slm_client import get_slm_client

        health = get_slm_client().health()
    except Exception as exc:
        return {"ok": False, "reachable": False, "detail": type(exc).__name__}
    health["ok"] = bool(health.get("reachable") and health.get("model_available"))
    return health


def public_health() -> dict:
    from app.services.blockchain_gateway import anchoring_configured

    runtime, problem = _runtime()
    database, storage = (problem or "error"), "unavailable"
    if runtime is not None:
        database = "ok" if _database(runtime)["ok"] else "error"
        store = _storage(runtime)
        storage = store["kind"] if store["ok"] else "unavailable"
    return {
        "status": "ok",
        "ocr": "available" if _ocr()["ok"] else "unavailable",
        "classifier_loaded": _classifier(load=False)["ok"],
        "database": database,
        "storage": storage,
        "anchoring": "configured" if anchoring_configured() else "disabled",
    }


def admin_health() -> dict:
    runtime, problem = _runtime()
    if runtime is None:
        down = {"ok": False, "detail": f"runtime {problem}"}
        database, storage = down, down
    else:
        database, storage = _database(runtime), _storage(runtime)
    return {
        "database": database,
        "ipfs": storage,
        "chain": _chain(),
        "ocr": _ocr(),
        "classifier": _classifier(load=True),
        "slm": _slm(),
    }

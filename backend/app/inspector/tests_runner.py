"""Run the project's automated test suites from the Inspector and stream their output live.

Only the fixed suites below can be started (no free-form commands). The tests run in a child
process with a CLEANED environment: the database URL, master key, IPFS and chain settings are
removed, so the tests use their own temporary SQLite databases and local files and can never touch
the evidence the demo is showing. One suite runs at a time.

Where the tests are found
  backend tests    <backend>/tests  (present when run from VS Code; in Docker the demo compose
                   override mounts them read-only at /app/tests)
  contract tests   <repo>/blockchain with node_modules installed (laptop only)
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from app.inspector import bus

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
TESTS_DIR = BACKEND_DIR / "tests"
CONTRACTS_DIR = REPO_DIR / "blockchain"

PYTEST_SUITES = {
    "integrity": ("Integrity core: custody chain, Merkle tree, roots, disclosure",
                  ["test_custody_chain.py", "test_merkle.py", "test_root_history.py",
                   "test_case_ledger.py", "test_disclosure.py"]),
    "crypto": ("Encryption and storage: AES-GCM, key wrapping, secure storage",
               ["test_case_crypto.py", "test_secure_storage.py", "test_storage.py",
                "test_hashing.py"]),
    "pipeline": ("Evidence pipeline and upload endpoint",
                 ["test_evidence_pipeline.py", "test_upload.py", "test_upload_validation.py"]),
    "blockchain": ("Blockchain gateway and anchoring after upload (in-memory chain)",
                   ["test_blockchain_gateway.py", "test_upload_anchoring.py"]),
    "analysis": ("Analysis: OCR, pHash, ELA, classifier, doxxing, severity",
                 ["test_ocr.py", "test_phash.py", "test_ela.py", "test_forensics_pipeline.py",
                  "test_classification.py", "test_doxxing.py", "test_severity.py"]),
    "summarizer": ("SLM layer and Evidence Summarizer guardrails (fake model)",
                   ["test_slm_client.py", "test_slm_roles.py", "test_summarizer.py",
                    "test_summary_api.py"]),
    "all": ("Full backend suite", []),
}
SECRET_ENV = ("DATABASE_URL", "FARDNAMA_KEK_FILE", "STORAGE_BACKEND", "IPFS_API_URL",
              "ETH_RPC_URL", "REGISTRY_ADDRESS", "ANCHOR_PRIVATE_KEY", "INSPECTOR_TOKEN",
              "POSTGRES_PASSWORD", "TEST_DATABASE_URL")

_lock = threading.Lock()
_active: Optional[str] = None
_counter = 0
_RESULT = re.compile(r"(PASSED|FAILED|SKIPPED|ERROR|XFAIL|XPASS)")


def _npm() -> Optional[str]:
    return shutil.which("npm") or shutil.which("npm.cmd")


def suites() -> list:
    have_tests = TESTS_DIR.is_dir()
    out = [{"id": key, "title": title, "kind": "pytest", "available": have_tests,
            "files": files} for key, (title, files) in PYTEST_SUITES.items()]
    out.append({"id": "contracts", "title": "EvidenceRegistry contract (Hardhat, 20 tests)",
                "kind": "hardhat",
                "available": (CONTRACTS_DIR / "node_modules").is_dir() and _npm() is not None,
                "files": ["blockchain/test/*.js"]})
    return out


def _command(suite: str) -> tuple:
    if suite == "contracts":
        return [_npm(), "test"], CONTRACTS_DIR
    title, files = PYTEST_SUITES[suite]
    targets = [str(TESTS_DIR / f) for f in files if (TESTS_DIR / f).exists()] or [str(TESTS_DIR)]
    return ([sys.executable, "-m", "pytest", "-v", "-rs", "--color=no", "-p", "no:cacheprovider",
             *targets], BACKEND_DIR)


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
    env.update(APP_ENV="development", PYTHONUNBUFFERED="1", FORCE_COLOR="0", NO_COLOR="1")
    # Opt-in: point the PostgreSQL and real-IPFS test variants at a SEPARATE test database and
    # node, never at the demo's own database.
    if os.getenv("INSPECTOR_TEST_DATABASE_URL"):
        env["TEST_DATABASE_URL"] = os.environ["INSPECTOR_TEST_DATABASE_URL"]
    if os.getenv("INSPECTOR_TEST_IPFS_URL"):
        env["IPFS_API_URL"] = os.environ["INSPECTOR_TEST_IPFS_URL"]
    return env


def start(suite: str) -> str:
    """Start a suite in the background; returns its id. Raises if one is already running."""
    global _active, _counter
    known = {s["id"]: s for s in suites()}
    if suite not in known:
        raise ValueError("unknown suite")
    if not known[suite]["available"]:
        raise RuntimeError("this suite is not available on this machine")
    with _lock:
        if _active is not None:
            raise RuntimeError("a test suite is already running")
        _counter += 1
        test_id = f"test-{_counter}"
        _active = test_id
    threading.Thread(target=_run, args=(test_id, suite), daemon=True).start()
    return test_id


def _run(test_id: str, suite: str) -> None:
    global _active
    cmd, cwd = _command(suite)
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    shown = " ".join(Path(c).name if i == 0 else c.replace(str(BACKEND_DIR) + os.sep, "")
                     for i, c in enumerate(cmd))
    bus.publish("test", "started", run_id=test_id, suite=suite, command=shown, cwd=str(cwd))
    started = time.perf_counter()
    code = -1
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, env=_env(), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1,
                                encoding="utf-8", errors="replace")
        for line in proc.stdout:
            line = line.rstrip("\n")
            # pytest -v prints one "file::test RESULT" line per test; the -rs summary repeats
            # skips without "::" in that position, so only per-test lines are counted.
            match = (_RESULT.search(line) if suite != "contracts" and "::" in line
                     and not line.startswith("SKIPPED [") else None)
            status = match.group(1) if match else None
            if suite == "contracts":
                stripped = line.strip()
                if re.match(r"^[✔✓]", stripped):
                    status = "PASSED"
                elif re.match(r"^\d+\) ", stripped):
                    status = "FAILED"
            if status == "PASSED":
                counts["passed"] += 1
            elif status in ("FAILED", "ERROR"):
                counts["failed"] += 1
            elif status == "SKIPPED":
                counts["skipped"] += 1
            bus.publish("test", "line", run_id=test_id, text=line, status=status,
                        counts=dict(counts))
        code = proc.wait()
    except Exception as exc:
        bus.publish("test", "line", run_id=test_id, text=f"could not start: {exc}",
                    status="ERROR", counts=dict(counts))
    finally:
        bus.publish("test", "finished", run_id=test_id, suite=suite, exit_code=code,
                    seconds=round(time.perf_counter() - started, 1), counts=counts)
        with _lock:
            _active = None

"""Tamper-evident audit log for the forensics endpoints (Section 5).

Every call to /api/forensics/* appends one JSON line: when it happened, which action, the
outcome and HTTP status, the SHA-256 of each input image and of the result. This answers
"who ran what on which image, and what came back" afterwards (STRIDE: repudiation).

What is NOT written, on purpose
  No image bytes, no file names (they can contain names of people), no error messages (they
  can repeat a file name), no OCR text and no IP addresses. Only hashes, codes and times.

Tamper evidence
  Each entry carries prev_hash (the previous entry's entry_hash; 64 zeros for the first) and
  entry_hash = SHA-256(prev_hash + canonical JSON of the entry). Editing, deleting or
  reordering any line breaks the chain, and verify_audit_log() reports the first bad line.
  This is the same idea as the custody chain in app/models/ledger.py, kept separate because
  the audit log covers API calls, not evidence items.

Configuration
  FARDNAMA_AUDIT_LOG   path of the log file. Default: backend/logs/forensics_audit.log
                       (*.log is git-ignored, so the log is never committed).

Limits (FYP-1)
  One backend process writes the file (a lock covers threads, not several worker processes).
  If the file cannot be written, the request still succeeds and the failure is logged to the
  server log ("fail open"), so a full disk cannot take the forensics API down.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

logger = logging.getLogger(__name__)

ENV_AUDIT_LOG = "FARDNAMA_AUDIT_LOG"
DEFAULT_AUDIT_LOG = Path(__file__).resolve().parents[2] / "logs" / "forensics_audit.log"
GENESIS_HASH = "0" * 64

_lock = threading.Lock()
_last_hash: dict = {}   # path -> entry_hash of the last line written by this process


def audit_log_path() -> Path:
    configured = os.getenv(ENV_AUDIT_LOG)
    return Path(configured) if configured else DEFAULT_AUDIT_LOG


def _canonical(entry: dict) -> bytes:
    text = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return text.encode("utf-8")


def _entry_hash(prev_hash: str, entry: dict) -> str:
    return hashlib.sha256(prev_hash.encode("ascii") + _canonical(entry)).hexdigest()


def _read_last_hash(path: Path) -> str:
    """entry_hash of the last line in the file, or the genesis hash for a new/empty file."""
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS_HASH
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        chunk = b""
        while pos > 0 and chunk.count(b"\n") < 2:
            step = min(4096, pos)
            pos -= step
            fh.seek(pos)
            chunk = fh.read(step) + chunk
    last = [line for line in chunk.splitlines() if line.strip()][-1]
    return json.loads(last)["entry_hash"]


def record(
    action: str,
    *,
    outcome: str,
    status_code: int,
    input_sha256: Optional[list] = None,
    result_sha256: Optional[str] = None,
    error_type: Optional[str] = None,
) -> Optional[dict]:
    """Append one entry. Returns the entry written, or None if writing failed."""
    path = audit_log_path()
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "event_id": str(uuid.uuid4()),
        "action": action,
        "outcome": outcome,
        "status_code": int(status_code),
        "input_sha256": list(input_sha256 or []),
        "result_sha256": result_sha256,
        "error_type": error_type,
    }
    try:
        with _lock:
            key = str(path)
            prev = _last_hash.get(key)
            if prev is None:
                path.parent.mkdir(parents=True, exist_ok=True)
                prev = _read_last_hash(path)
            entry["prev_hash"] = prev
            entry["entry_hash"] = _entry_hash(prev, {k: v for k, v in entry.items()
                                                     if k != "entry_hash"})
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
            _last_hash[key] = entry["entry_hash"]
        return entry
    except Exception:  # fail open: never break the request because of the audit log
        logger.exception("Could not write the forensics audit log at %s", path)
        return None


def verify_audit_log(path: Optional[Path] = None) -> dict:
    """Recompute the chain. Returns {"ok", "entries", "first_bad_line", "reason"}."""
    path = Path(path) if path is not None else audit_log_path()
    if not path.exists():
        return {"ok": True, "entries": 0, "first_bad_line": None, "reason": "no log file yet"}
    prev = GENESIS_HASH
    count = 0
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                return {"ok": False, "entries": count, "first_bad_line": number,
                        "reason": "line is not valid JSON"}
            if entry.get("prev_hash") != prev:
                return {"ok": False, "entries": count, "first_bad_line": number,
                        "reason": "prev_hash does not match the previous entry (line removed, "
                                  "added or reordered)"}
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            if _entry_hash(prev, body) != entry.get("entry_hash"):
                return {"ok": False, "entries": count, "first_bad_line": number,
                        "reason": "entry_hash does not match the content (line edited)"}
            prev = entry["entry_hash"]
            count += 1
    return {"ok": True, "entries": count, "first_bad_line": None, "reason": None}


def reset_audit_cache() -> None:
    """Forget the cached last hash (tests, or after the log file was rotated)."""
    with _lock:
        _last_hash.clear()


@dataclass
class AuditCall:
    """Filled in by an endpoint while it runs; written by audited() when it finishes."""

    action: str
    input_sha256: list = field(default_factory=list)
    result_sha256: Optional[str] = None


@contextmanager
def audited(action: str) -> Iterator[AuditCall]:
    """Write one audit entry for the block, whatever its outcome.

    ok        the block finished; status 200
    rejected  the block raised an exception with a status_code below 500 (HTTPException 4xx)
    error     anything else; status 500, only the exception's type name is kept
    The exception is always re-raised unchanged.
    """
    call = AuditCall(action=action)
    try:
        yield call
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        if isinstance(status, int) and status < 500:
            record(action, outcome="rejected", status_code=status,
                   input_sha256=call.input_sha256, error_type=type(exc).__name__)
        else:
            record(action, outcome="error", status_code=status or 500,
                   input_sha256=call.input_sha256, error_type=type(exc).__name__)
        raise
    record(action, outcome="ok", status_code=200, input_sha256=call.input_sha256,
           result_sha256=call.result_sha256)

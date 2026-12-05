"""Check that the forensics audit log has not been edited, reordered or cut.

Usage (from backend/):
  python scripts/verify_audit_log.py             # FARDNAMA_AUDIT_LOG, else
                                                 # logs/forensics_audit.log
  python scripts/verify_audit_log.py path/to/log
Exit code 0 when the chain is intact, 1 when it is broken (the first bad line is printed).
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.audit import audit_log_path, verify_audit_log  # noqa: E402


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else audit_log_path()
    result = verify_audit_log(path)
    if result["ok"]:
        print(f"OK: {result['entries']} entries, chain intact ({path})")
        sys.exit(0)
    print(f"BROKEN at line {result['first_bad_line']}: {result['reason']} ({path})")
    sys.exit(1)


if __name__ == "__main__":
    main()
